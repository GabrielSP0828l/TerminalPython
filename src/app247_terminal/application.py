import os

from app247_terminal.ui.screens.offline_overlay import OfflineOverlay

os.environ["QT_AUTO_SCREEN_SCALE_FACTOR"] = "0"
os.environ["QT_SCALE_FACTOR"] = "1"

import logging
import time

from PyQt5.QtCore import Qt, QTimer
from PyQt5.QtGui import QColor, QPalette

from PyQt5.QtWidgets import (
    QApplication, QMainWindow, QStackedWidget,
    QVBoxLayout, QWidget, QSizePolicy, QMessageBox, QLabel
)

from app247_terminal.models.terminal import Terminal
from app247_terminal.ui.responsive import layout_profile
from app247_terminal.ui import texts
from app247_terminal.ui.styles.theme import Theme
from app247_terminal.ui.styles.tokens import Colors, Spacing
from app247_terminal.ui.brand import BrandLogo, FadeStackedWidget
from app247_terminal.ui.inactivity import InactivityMonitor
from app247_terminal.ui.window_geometry import WindowGeometryLogger
from app247_terminal.models.purchase_session import CompraSession
from app247_terminal.repositories.active_payment_repository import ActivePaymentStore
from app247_terminal.services.sync_service import SyncService
from app247_terminal.services.terminal_socket import TerminalSocket
from app247_terminal.services.factory_reset import (
    FactoryResetService,
    ResetBlockedActivePayment,
    ResetBlockedCriticalState,
)
from app247_terminal.services.terminal_lifecycle import (
    TerminalLifecycleApi,
    TerminalLifecycleCheckThread,
    TerminalResetPolicy,
)
from app247_terminal.services.internet_monitor import InternetMonitor
from app247_terminal.services.telemetry_service import TelemetryService
from app247_terminal.services.purchase_api import ActivePaymentRecoveryWorker
from app247_terminal.services.terminal_auth import (
    TerminalCredentialMissing,
    TerminalCredentialStore,
)
from app247_terminal.services.backend_client import terminal_access_state
from app247_terminal.config.settings import IS_PRODUCTION

from app247_terminal.ui.screens.terminal_registration import CadastroTerminalScreen
from app247_terminal.ui.screens.admin_auth import AdminAuthScreen
from app247_terminal.ui.screens.confirmation import ConfirmacaoScreen
from app247_terminal.ui.screens.purchase_confirmation import ConfirmacaoCompraScreen
from app247_terminal.ui.screens.settings import ConfiguracaoScreen
from app247_terminal.ui.screens.app_payment import AppPaymentScreen
from app247_terminal.ui.screens.welcome import TelaBemVindos
from app247_terminal.ui.screens.payment import PagamentoScreen
from app247_terminal.ui.screens.keyboard import TecladoScreen
from app247_terminal.ui.screens.terminal import TerminalScreen
from app247_terminal.services import shutdown_budget


class MainWindow(QMainWindow):
    # Aviso de reset chega por WebSocket; a consulta periódica é só a rede de
    # segurança e cada uma gasta cota da entrada pública.
    LIFECYCLE_CHECK_INTERVAL_MS = 300000
    ACCESS_PROBE_INTERVAL_SECONDS = 30

    def __init__(self):
        super().__init__()
        self.factory_reset_service = FactoryResetService()
        self._startup_recovery_error = None
        try:
            self.factory_reset_service.apply_pending()
        except ResetBlockedActivePayment:
            logging.getLogger(__name__).warning(
                "[TERMINAL-RESET] RESET_BLOCKED_ACTIVE_PAYMENT no startup"
            )
        except ResetBlockedCriticalState:
            self._startup_recovery_error = "SQLITE_INTEGRITY_FAILED"
            logging.getLogger(__name__).exception(
                "[LOCAL-STATE] reset bloqueado: estado critico nao verificavel"
            )
        self.lifecycle_api = TerminalLifecycleApi(
            reset_service=self.factory_reset_service
        )
        self._lifecycle_worker = None
        self._factory_reset_pending = None
        self._last_access_probe = None
        # None = ainda sem resposta do bootstrap; só False bloqueia o checkout.
        self.payment_configured = None
        self.no_internet_popup = None
        self.is_offline = False
        self._operacao_iniciada = False
        self.sync_thread = None
        self.sync_service = None
        self.socket = None
        self.internet_monitor = None
        self.telemetry_service = None
        self._network_settings_active = False
        try:
            self.active_payment_store = ActivePaymentStore()
        except Exception:
            self.active_payment_store = None
            self._startup_recovery_error = "SQLITE_INTEGRITY_FAILED"
            logging.getLogger(__name__).exception(
                "[LOCAL-STATE] SQLite indisponivel; operacao comercial bloqueada"
            )
        self.compra_session = CompraSession(
            self,
            payment_store=self.active_payment_store,
            terminal_id_provider=self._current_terminal_id,
        )
        self.compra_session.state_changed.connect(
            self._retry_pending_factory_reset
        )
        self._expiring_checkout_generation = None
        self._shutdown_authorized = False
        self._shutdown_started = False
        # Sinal que iniciou o encerramento; None quando veio do painel/backend.
        self._shutdown_signal = None
        self._restart_requested = False
        self._services_stopped = False
        self.identity_recovery_worker = None
        self.identity_recovery_timer = QTimer(self)
        self.identity_recovery_timer.setSingleShot(True)
        self.identity_recovery_timer.timeout.connect(
            self._start_identity_recovery
        )
        self.device_auth_guard_timer = QTimer(self)
        self.device_auth_guard_timer.setInterval(1000)
        self.device_auth_guard_timer.timeout.connect(self._guard_device_auth)
        self.device_auth_guard_timer.start()
        self._sale_unavailable_reasons = ()
        self.sale_availability_timer = QTimer(self)
        self.sale_availability_timer.setInterval(2000)
        self.sale_availability_timer.timeout.connect(self._atualizar_disponibilidade_venda)
        self.sale_availability_timer.start()

        self.setWindowTitle("24/7 Terminal")
        # Telas com card central não pintam a própria margem; sem isto a
        # borda aparece no cinza padrão do sistema.
        palette = self.palette()
        palette.setColor(QPalette.Window, QColor(Colors.BACKGROUND_PRIMARY))
        self.setPalette(palette)

        # -----------------------------
        # CENTRAL WIDGET
        # -----------------------------
        self.central_widget = QWidget(self)
        self.setCentralWidget(self.central_widget)

        # -----------------------------
        # STACKED RESPONSIVO
        # -----------------------------
        self.stacked_widget = FadeStackedWidget()
        self.stacked_widget.setSizePolicy(
            QSizePolicy.Expanding,
            QSizePolicy.Expanding
        )

        # -----------------------------
        # LAYOUT CORRETO (FULL SCREEN)
        # -----------------------------
        layout = QVBoxLayout()
        self.central_widget.setLayout(layout)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)
        layout.addWidget(self.stacked_widget)

        # -----------------------------
        # TELAS
        # -----------------------------
        self.welcome = TelaBemVindos(self)
        # self.login = LoginScreen(self)
        self.cadastro_terminal = CadastroTerminalScreen(self)
        self.configuracao = ConfiguracaoScreen(self)
        self.admin_auth = AdminAuthScreen(self)
        self.offline_overlay = OfflineOverlay(self)
        self.offline_overlay.hide()
        self.local_recovery_screen = self._build_local_recovery_screen()
        self.identity_recovery_screen = self._build_identity_recovery_screen()


        self.stacked_widget.addWidget(self.welcome)
        # self.stacked_widget.addWidget(self.login)
        self.stacked_widget.addWidget(self.cadastro_terminal)
        self.stacked_widget.addWidget(self.configuracao)
        self.stacked_widget.addWidget(self.admin_auth)
        self.stacked_widget.addWidget(self.local_recovery_screen)
        self.stacked_widget.addWidget(self.identity_recovery_screen)

        # -----------------------------
        # OUTRAS TELAS (lazy init)
        # -----------------------------
        self.terminal = None
        self.pagamento = None
        self.teclado = None
        self.app_payment = None
        self.confirmacao = None
        self.confirmacao_compra = None
        self.inactivity_monitor = None

        pending_payment = (
            self.active_payment_store.load()
            if self.active_payment_store is not None else None
        )
        credential_available = self._credential_available()
        if self._startup_recovery_error:
            self.stacked_widget.setCurrentWidget(self.local_recovery_screen)
        elif pending_payment and not credential_available:
            self.compra_session.restore_pending_payment()
            logging.getLogger(__name__).error(
                "[PAYMENT-RECOVERY] pagamento preservado; credencial do "
                "equipamento precisa ser reprovisionada antes da reconciliacao"
            )
            self._mostrar_reprovisionamento_com_pagamento()
        elif Terminal.is_activated() and credential_available:
            self.iniciar_operacao_terminal()
            self.stacked_widget.setCurrentWidget(self.welcome)

        elif pending_payment:
            self.compra_session.restore_pending_payment()
            self.stacked_widget.setCurrentWidget(self.identity_recovery_screen)
            QTimer.singleShot(0, self._start_identity_recovery)
        else:
            if Terminal.is_activated() and not credential_available:
                self.cadastro_terminal.activation_timer.start(
                    self.cadastro_terminal.POLL_INTERVAL_MS
                )
                QTimer.singleShot(0, self.cadastro_terminal.verificar_ativacao)
            self.stacked_widget.setCurrentWidget(self.cadastro_terminal)

    @staticmethod
    def _credential_available():
        """Credencial ilegível/insegura equivale a ausente, sem derrubar a GUI."""
        try:
            return bool(TerminalCredentialStore().load())
        except TerminalCredentialMissing as error:
            logging.getLogger(__name__).error(
                "[TERMINAL-AUTH] credencial do dispositivo inutilizável: %s", error
            )
            return False

    def _guard_device_auth(self):
        state = terminal_access_state.get()
        if state not in {"AUTH_REQUIRED", "FORBIDDEN"} or self._restart_requested:
            return
        self._probe_device_access()
        self._set_checkout_interactions_enabled(False)
        if (state == "AUTH_REQUIRED"
                and TerminalResetPolicy.has_unresolved_payment(self.compra_session)):
            # Credencial recusada: o QR reprovisiona o mesmo Terminal e a compra é
            # reconciliada depois, com a credencial nova.
            self._mostrar_reprovisionamento_com_pagamento()
            return
        if TerminalResetPolicy.has_unresolved_payment(self.compra_session):
            if self.stacked_widget.currentWidget() is not self.identity_recovery_screen:
                logging.getLogger(__name__).error(
                    "[TERMINAL-AUTH] pagamento preservado; operacao bloqueada "
                    "ate a autorizacao do equipamento ser restaurada state=%s",
                    state,
                )
            self._show_identity_recovery(blocked=True)
            self.stacked_widget.setCurrentWidget(self.identity_recovery_screen)
            return
        # Sem compra pendente, qualquer Terminal aprovado serve.
        self.cadastro_terminal.exigir_mesmo_terminal(None)
        message = (
            texts.ACTIVATION_CREDENTIAL_REVOKED
            if state == "AUTH_REQUIRED"
            else texts.ACTIVATION_NO_PERMISSION
        )
        self.cadastro_terminal._atualizar_status(message, True)
        if not self.cadastro_terminal.activation_timer.isActive():
            self.cadastro_terminal.activation_timer.start(
                self.cadastro_terminal.POLL_INTERVAL_MS
            )
        self.stacked_widget.setCurrentWidget(self.cadastro_terminal)

    def _mostrar_reprovisionamento_com_pagamento(self):
        terminal_id = self.current_terminal_id()
        if not terminal_id:
            # Sem saber de qual Terminal é a compra, não há como exigir o mesmo.
            self._show_identity_recovery(blocked=True)
            self.stacked_widget.setCurrentWidget(self.identity_recovery_screen)
            return
        self.cadastro_terminal.exigir_mesmo_terminal(terminal_id)
        self.cadastro_terminal._atualizar_status(texts.ACTIVATION_PENDING_PAYMENT, True)
        if not self.cadastro_terminal.activation_timer.isActive():
            self.cadastro_terminal.activation_timer.start(
                self.cadastro_terminal.POLL_INTERVAL_MS
            )
            QTimer.singleShot(0, self.cadastro_terminal.verificar_ativacao)
        if self.stacked_widget.currentWidget() is not self.cadastro_terminal:
            logging.getLogger(__name__).error(
                "[TERMINAL-AUTH] pagamento preservado; aguardando reprovisionamento "
                "do mesmo Terminal terminalId=%s", terminal_id,
            )
            self.stacked_widget.setCurrentWidget(self.cadastro_terminal)

    def _probe_device_access(self):
        """Reconsulta o bootstrap enquanto bloqueado, sem exigir reinício."""
        if self._startup_recovery_error:
            return
        now = time.monotonic()
        if (self._last_access_probe is not None
                and now - self._last_access_probe
                < self.ACCESS_PROBE_INTERVAL_SECONDS):
            return
        self._last_access_probe = now
        self._check_terminal_lifecycle("ACCESS_RECOVERY")

    def _restore_device_access(self):
        """Bootstrap 200 prova a credencial: libera a venda e preserva pagamento."""
        if terminal_access_state.get() not in {"AUTH_REQUIRED", "FORBIDDEN"}:
            return
        logging.getLogger(__name__).warning(
            "[TERMINAL-AUTH] autorizacao confirmada pelo backend; operacao liberada"
        )
        terminal_access_state.set("OPERATIONAL")
        self._last_access_probe = None
        self.cadastro_terminal.activation_timer.stop()
        if self.terminal is None:
            self.iniciar_operacao_terminal()
            self.setCurrentWidget(self.welcome)
            return
        session = self.compra_session
        if session.payment_in_flight or session.order_id:
            self.pagamento.mostrar_reconciliacao_pendente(origin="ACCESS_RECOVERY")
            return
        self.reset_compra(outcome="cancelled")
        self.setCurrentWidget(self.welcome)

    RESTART_NOTICE_MS = 4000

    def concluir_reprovisionamento(self, terminal_id_anterior, terminal_id_novo):
        """Credencial nova instalada pelo pareamento após o backend recusar a antiga."""
        if (self.terminal is not None and terminal_id_anterior
                and terminal_id_anterior != terminal_id_novo):
            # Serviços, catálogo e pagamento estão presos ao Terminal antigo: reabrir
            # o processo é mais seguro do que trocar a identidade com tudo rodando.
            logging.getLogger(__name__).warning(
                "[TERMINAL-AUTH] reprovisionado para outro Terminal; reiniciando"
            )
            self._restart_requested = True
            # Deixa "Ativado como …" visível antes de fechar; o systemd reabre.
            QTimer.singleShot(self.RESTART_NOTICE_MS, self.encerrar_terminal)
            return
        logging.getLogger(__name__).warning(
            "[TERMINAL-AUTH] equipamento reprovisionado por pareamento"
        )
        self._restore_device_access()

    @property
    def restart_requested(self):
        """Encerramento que deve voltar sozinho (systemd reabre código != 0)."""
        return self._restart_requested

    def _motivos_venda_indisponivel(self):
        """Só bloqueia com causa confirmada; estado ainda desconhecido não bloqueia."""
        reasons = []
        if self.payment_configured is False:
            reasons.append("PAYMENT_NOT_CONFIGURED")
        sync_service = getattr(self, "sync_service", None)
        if sync_service is not None and sync_service.active_products == 0:
            reasons.append("EMPTY_CATALOG")
        return tuple(reasons)

    def _atualizar_disponibilidade_venda(self):
        reasons = self._motivos_venda_indisponivel()
        if reasons != self._sale_unavailable_reasons:
            self._sale_unavailable_reasons = reasons
            if reasons:
                logging.getLogger(__name__).warning(
                    "[SALE] terminal indisponível para venda motivos=%s",
                    ",".join(reasons),
                )
            else:
                logging.getLogger(__name__).info("[SALE] terminal disponível para venda")
        self.welcome.definir_venda_disponivel(not reasons)

    def _build_state_screen(self, title_text, message_text):
        """Tela de bloqueio no tema: logotipo, título e mensagem centralizados."""
        page = QWidget(self)
        page.setProperty("role", "page")
        page.setAttribute(Qt.WA_StyledBackground, True)
        page.setStyleSheet(Theme.page_stylesheet())
        layout = QVBoxLayout(page)
        layout.setContentsMargins(
            Spacing.XXXL, Spacing.XXXL, Spacing.XXXL, Spacing.XXXL
        )
        layout.setSpacing(Spacing.XL)
        logo = BrandLogo(parent=page)
        logo.setFixedHeight(140)
        title = QLabel(title_text, page)
        title.setProperty("role", "pageTitle")
        title.setAlignment(Qt.AlignCenter)
        title.setWordWrap(True)
        message = QLabel(message_text, page)
        message.setProperty("role", "pageSubtitle")
        message.setAlignment(Qt.AlignCenter)
        message.setWordWrap(True)
        layout.addStretch(1)
        layout.addWidget(logo)
        layout.addWidget(title)
        layout.addWidget(message)
        layout.addStretch(1)
        return page, title, message

    def _build_local_recovery_screen(self):
        # O motivo técnico (integridade do armazenamento) fica só no log.
        page, _title, _message = self._build_state_screen(
            texts.UNAVAILABLE_TITLE, texts.UNAVAILABLE_MESSAGE
        )
        return page

    def _build_identity_recovery_screen(self):
        (page, self.identity_recovery_title,
         self.identity_recovery_status) = self._build_state_screen(
            texts.RECOVERY_CONFIRMING_TITLE, texts.RECOVERY_CONFIRMING_MESSAGE
        )
        return page

    def _show_identity_recovery(self, blocked):
        """``blocked``: esperar não resolve, só o administrador libera."""
        if blocked:
            title, message = texts.UNAVAILABLE_TITLE, texts.UNAVAILABLE_MESSAGE
        else:
            title = texts.RECOVERY_CONFIRMING_TITLE
            message = texts.RECOVERY_CONFIRMING_MESSAGE
        self.identity_recovery_title.setText(title)
        self.identity_recovery_status.setText(message)

    def _start_identity_recovery(self):
        if self._shutdown_started or self.active_payment_store is None:
            return
        if (self.identity_recovery_worker is not None
                and self.identity_recovery_worker.isRunning()):
            return
        terminal_id = self.current_terminal_id()
        if not terminal_id:
            logging.getLogger(__name__).error(
                "[PAYMENT-RECOVERY] checkpoint sem identidade suficiente; "
                "nova compra permanece bloqueada"
            )
            self._show_identity_recovery(blocked=True)
            return
        worker = ActivePaymentRecoveryWorker(terminal_id, parent=self)
        self.identity_recovery_worker = worker
        worker.succeeded.connect(self._identity_recovery_received)
        worker.failed.connect(self._identity_recovery_failed)
        worker.finished.connect(
            lambda expected=worker: self._identity_recovery_finished(expected)
        )
        worker.start()

    def _identity_recovery_received(self, data):
        session = self.compra_session
        if isinstance(data, dict) and data.get("orderId"):
            session.adopt_backend_payment(data)
            outcome = session.apply_status(
                data.get("orderId"), data.get("status"),
                data.get("paymentAttemptId") or data.get("paymentId"),
            )
            if outcome in {"APPROVED", "FAILED"}:
                self._complete_identity_recovery(outcome)
                return
            logging.getLogger(__name__).warning(
                "[PAYMENT-RECOVERY] pagamento remoto ainda ativo ou incerto; "
                "nova verificacao em 30 s"
            )
            self._show_identity_recovery(blocked=False)
            self.identity_recovery_timer.start(30000)
            return
        session.clear_unresolved_after_authoritative_absence()
        self._complete_identity_recovery("ABSENT")

    def _identity_recovery_failed(self, message):
        logging.getLogger(__name__).warning(
            "[PAYMENT-RECOVERY] identidade local ausente; consulta falhou: %s",
            message,
        )
        self.compra_session.mark_reconciliation_pending()
        self._show_identity_recovery(blocked=False)
        self.identity_recovery_timer.start(30000)

    def _identity_recovery_finished(self, worker):
        if self.identity_recovery_worker is worker:
            self.identity_recovery_worker = None
        worker.deleteLater()

    def _complete_identity_recovery(self, outcome):
        logging.getLogger(__name__).warning(
            "[PAYMENT-RECOVERY] concluida sem identidade local outcome=%s", outcome
        )
        self.identity_recovery_timer.stop()
        self.compra_session.reset()
        self.cadastro_terminal.activation_timer.start(
            self.cadastro_terminal.POLL_INTERVAL_MS
        )
        self.stacked_widget.setCurrentWidget(self.cadastro_terminal)

    def handle_internet(self, online):
        if online:
            if self.is_offline:
                self.is_offline = False
                self.offline_overlay.hide()
            return

        # OFFLINE
        if self._network_settings_active:
            self.is_offline = True
            self.offline_overlay.hide()
            return
        if not self.is_offline:
            self.is_offline = True
            self.offline_overlay.resize(self.size())
            self.offline_overlay.show()
            self.offline_overlay.raise_()
            self.offline_overlay.activateWindow()

    def set_network_settings_active(self, active):
        self._network_settings_active = bool(active)
        if active:
            self.offline_overlay.hide()
        elif self.is_offline:
            self.offline_overlay.resize(self.size())
            self.offline_overlay.show()
            self.offline_overlay.raise_()


    def inicializar_terminal(self):

        if self.terminal is not None:
            return

        terminal_config = Terminal.load_or_none()
        self.compra_session.restore_pending_payment(
            terminal_config.terminalId if terminal_config is not None else None
        )

        self.terminal = TerminalScreen(self)
        self.pagamento = PagamentoScreen(self)
        self.teclado = TecladoScreen(self)
        self.app_payment = AppPaymentScreen(self)
        self.confirmacao = ConfirmacaoScreen(self)
        self.confirmacao_compra = ConfirmacaoCompraScreen(self)

        self.stacked_widget.addWidget(self.confirmacao)
        self.stacked_widget.addWidget(self.confirmacao_compra)
        self.stacked_widget.addWidget(self.app_payment)
        self.stacked_widget.addWidget(self.teclado)
        self.stacked_widget.addWidget(self.terminal)
        self.stacked_widget.addWidget(self.pagamento)

        self.compra_session.expired.connect(self._checkout_session_expired)
        self.inactivity_monitor = InactivityMonitor(
            self.stacked_widget, (self.terminal, self.confirmacao_compra), self
        )
        self.inactivity_monitor.expired.connect(self.encerrar_compra_por_inatividade)
        QTimer.singleShot(0, self.pagamento.recuperar_apos_startup)

    @staticmethod
    def _current_terminal_id():
        terminal = Terminal.load_or_none()
        return terminal.terminalId if terminal is not None else None

    def current_terminal_id(self):
        terminal_id = self._current_terminal_id()
        if terminal_id or self.active_payment_store is None:
            return terminal_id
        snapshot = self.active_payment_store.load()
        return snapshot.get("terminal_id") if snapshot else None

    def _checkout_session_expired(self, generation):
        """Processa uma única expiração e delega só a reconciliação financeira."""
        session = self.compra_session
        if not generation or generation != session.generation:
            return
        if self._expiring_checkout_generation == generation:
            return

        self._expiring_checkout_generation = generation
        logging.getLogger(__name__).warning(
            "[CHECKOUT-SESSION] expiring session generation=%s", generation
        )
        self._set_checkout_interactions_enabled(False)

        if session.payment_in_flight or session.order_id or session.cart_id:
            self.pagamento.tratar_timeout_global(generation)
            return
        self.complete_checkout_expiration(generation)

    def encerrar_compra_por_inatividade(self):
        """Inatividade nunca cancela cobrança: segue o caminho do teto de 10 min."""
        logger = logging.getLogger(__name__)
        # Um aviso aberto ficaria sobre a tela do próximo cliente.
        modal = QApplication.activeModalWidget()
        if isinstance(modal, QMessageBox):
            modal.reject()
        session = self.compra_session
        if session.started_at is not None:
            if not session.expire_for_inactivity():
                logger.info("[CHECKOUT-INACTIVITY] sessão já em encerramento")
            return
        if session.payment_in_flight or session.order_id:
            self.pagamento.mostrar_reconciliacao_pendente(origin="INACTIVITY")
            return
        # Lista aberta sem produto nem cliente: não há compra a encerrar.
        logger.warning("[CHECKOUT-INACTIVITY] compra vazia; voltando ao início")
        self.reset_compra(outcome="cancelled")
        self.setCurrentWidget(self.welcome)

    def complete_checkout_expiration(self, generation):
        """Conclui no controlador o reset de uma sessão expirada sem pendência."""
        if not generation or generation != self.compra_session.generation:
            return
        logging.getLogger(__name__).warning(
            "[CHECKOUT-SESSION] resetting purchase generation=%s", generation
        )
        self.reset_compra(outcome="cancelled")
        logging.getLogger(__name__).warning(
            "[CHECKOUT-SESSION] returning to welcome screen"
        )
        self.setCurrentWidget(self.welcome)
        self._expiring_checkout_generation = None

    def _set_checkout_interactions_enabled(self, enabled):
        if self.terminal is not None:
            self.terminal.set_checkout_interactions_enabled(enabled)
        if self.confirmacao_compra is not None:
            self.confirmacao_compra.set_checkout_interactions_enabled(enabled)

    def iniciar_operacao_terminal(self):
        if self._operacao_iniciada:
            return
        if not self._credential_available():
            terminal_access_state.set("AUTH_REQUIRED")
            return

        self.sync_service = SyncService()
        self.inicializar_terminal()
        self.sync_thread = self.sync_service.iniciar_sync_em_thread()
        self.socket = TerminalSocket()
        self.socket.start()
        self.internet_monitor = InternetMonitor(
            interval=3,
            channel_state_provider=lambda: self.socket.connection_state,
        )
        self.internet_monitor.status_changed.connect(self.handle_internet)
        self.internet_monitor.start()
        self.telemetry_service = TelemetryService(
            sync_service=self.sync_service,
            purchase_session=self.compra_session,
            websocket_state_provider=lambda: (
                self.terminal.listener.connection_state
                if self.terminal is not None else "DISCONNECTED"
            ),
            screen_provider=lambda: QApplication.primaryScreen(),
        )
        self.telemetry_service.start()
        self._operacao_iniciada = True

        self.terminal.listener.factory_reset_required.connect(
            self._on_factory_reset_hint, Qt.QueuedConnection
        )
        self.terminal.listener.lifecycle_check_requested.connect(
            self._check_terminal_lifecycle, Qt.QueuedConnection
        )
        self.lifecycle_timer = QTimer(self)
        self.lifecycle_timer.setInterval(self.LIFECYCLE_CHECK_INTERVAL_MS)
        self.lifecycle_timer.timeout.connect(
            lambda: self._check_terminal_lifecycle("PERIODIC_BOOTSTRAP")
        )
        self.lifecycle_timer.start()
        QTimer.singleShot(
            0, lambda: self._check_terminal_lifecycle("APPLICATION_STARTUP")
        )

    def _on_factory_reset_hint(self, payload):
        logging.getLogger(__name__).warning(
            "[TERMINAL-RESET] aviso WebSocket recebido; confirmando via HTTP"
        )
        self._check_terminal_lifecycle("WEBSOCKET_RESET_HINT")

    def marcar_pagamento_indisponivel(self, origin):
        """Recusa do backend vale até o próximo bootstrap dizer o contrário."""
        if self.payment_configured is not False:
            logging.getLogger(__name__).warning(
                "[TERMINAL-PAYMENT] pagamento indisponível origin=%s", origin
            )
        self.payment_configured = False
        self._check_terminal_lifecycle(origin)

    def _check_terminal_lifecycle(self, origin="BOOTSTRAP"):
        terminal = Terminal.load_or_none()
        if terminal is None or self._shutdown_started:
            return
        if self._lifecycle_worker is not None and self._lifecycle_worker.isRunning():
            return
        worker = TerminalLifecycleCheckThread(
            terminal.terminalId, api=self.lifecycle_api, parent=self
        )
        self._lifecycle_worker = worker
        worker.result_ready.connect(
            lambda response, source=origin: self._handle_lifecycle_response(
                response, source
            )
        )
        worker.finished.connect(self._lifecycle_check_finished)
        worker.start()

    def _lifecycle_check_finished(self):
        worker = self._lifecycle_worker
        self._lifecycle_worker = None
        if worker is not None:
            worker.deleteLater()

    def _handle_lifecycle_response(self, response, origin):
        if not isinstance(response, dict):
            # Timeout, 5xx, offline ou JSON inválido: nunca resetar.
            return
        state = response.get("state")
        if state in {"ACTIVE", "PAYMENT_NOT_CONFIGURED"}:
            configured = state == "ACTIVE"
            if configured != self.payment_configured:
                logging.getLogger(__name__).info(
                    "[TERMINAL-PAYMENT] pagamento configurado=%s origin=%s",
                    configured, origin,
                )
            self.payment_configured = configured
            self._restore_device_access()
            return
        if state != "RESET_REQUIRED":
            return
        logging.getLogger(__name__).warning(
            "[TERMINAL-RESET] estado autoritativo recebido origin=%s reason=%s",
            origin, response.get("reason"),
        )
        if TerminalResetPolicy.has_unresolved_payment(self.compra_session):
            self._factory_reset_pending = response
            logging.getLogger(__name__).warning(
                "[TERMINAL-RESET] adiado para reconciliar pagamento em andamento"
            )
            if self.terminal is not None:
                self.terminal.verificar_pagamento_apos_reconexao()
            return
        self._execute_factory_reset(response)

    def _retry_pending_factory_reset(self, _state):
        if self._factory_reset_pending is None:
            return
        if TerminalResetPolicy.has_unresolved_payment(self.compra_session):
            return
        response, self._factory_reset_pending = self._factory_reset_pending, None
        self._execute_factory_reset(response)

    def _execute_factory_reset(self, response):
        terminal = Terminal.load_or_none()
        if terminal is None or self._shutdown_started:
            return
        self.lifecycle_api.notify_started(terminal.terminalId)
        try:
            self.factory_reset_service.request_reset(
                terminal_id=terminal.terminalId,
                reason=response.get("reason") or "RESET_REQUIRED",
                remote=True,
            )
        except OSError:
            logging.getLogger(__name__).exception(
                "[TERMINAL-RESET] não foi possível persistir o marcador"
            )
            return
        self.encerrar_terminal()

    def closeEvent(self, event):
        if not self._shutdown_authorized:
            event.ignore()
            return
        self._parar_servicos()
        event.accept()

    def abrir_configuracoes(self):
        if self.is_offline:
            self.set_network_settings_active(True)
        return_widget = self.stacked_widget.currentWidget()
        self.admin_auth.iniciar(return_widget)
        self.stacked_widget.setCurrentWidget(self.admin_auth)

    def abrir_wifi_pre_ativacao(self):
        if Terminal.is_activated() or self._startup_recovery_error:
            return
        self.configuracao.entrar_pre_ativacao(self.cadastro_terminal)
        self.stacked_widget.setCurrentWidget(self.configuracao)

    def abrir_menu_admin_autenticado(self, return_widget):
        self.configuracao.entrar(return_widget)
        self.stacked_widget.setCurrentWidget(self.configuracao)

    def cancelar_autenticacao_admin(self, return_widget):
        self.set_network_settings_active(False)
        self.stacked_widget.setCurrentWidget(return_widget or self.welcome)

    def encerrar_menu_admin(self, return_widget):
        self.stacked_widget.setCurrentWidget(return_widget or self.welcome)

    def encerrar_por_sinal(self, signal_name):
        """SIGTERM/SIGINT do systemd: mesmo encerramento cooperativo do painel."""
        logging.getLogger(__name__).warning(
            "[LIFECYCLE] sinal %s recebido; encerrando de forma cooperativa "
            "paymentInFlight=%s orderId=%s",
            signal_name,
            self.compra_session.payment_in_flight,
            self.compra_session.order_id,
        )
        if not self._shutdown_started:
            self._shutdown_signal = signal_name
        self.encerrar_terminal()

    def encerrar_terminal(self):
        if self._shutdown_started:
            return
        self._shutdown_started = True
        self._shutdown_authorized = True
        self._parar_servicos()
        app = QApplication.instance()
        if app is not None:
            app.quit()

    @property
    def shutdown_signal(self):
        """Nome do sinal que encerrou o Terminal, ou None se foi o painel/backend."""
        return self._shutdown_signal

    @property
    def shutdown_was_requested(self):
        """Indica um encerramento cooperativo solicitado pelo fluxo administrativo."""
        return self._shutdown_started and self._shutdown_authorized

    def _parar_servicos(self):
        if self._services_stopped:
            return
        self._services_stopped = True
        # Todas as esperas abaixo dividem um único prazo (TimeoutStopSec=30).
        shutdown_budget.begin_shutdown()
        self.compra_session.stop()
        self.welcome.stop()
        self.cadastro_terminal.activation_timer.stop()
        lifecycle_timer = getattr(self, "lifecycle_timer", None)
        if lifecycle_timer is not None:
            lifecycle_timer.stop()
        identity_timer = getattr(self, "identity_recovery_timer", None)
        if identity_timer is not None:
            identity_timer.stop()
        identity_worker = getattr(self, "identity_recovery_worker", None)
        if identity_worker is not None and identity_worker.isRunning():
            identity_worker.requestInterruption()
            identity_worker.wait(shutdown_budget.wait_ms(25000))
        if self.cadastro_terminal.activation_worker.isRunning():
            self.cadastro_terminal.activation_worker.requestInterruption()
            self.cadastro_terminal.activation_worker.wait(shutdown_budget.wait_ms(500))
        if self.confirmacao is not None:
            self.confirmacao.stop()
        configuracao = getattr(self, "configuracao", None)
        if configuracao is not None:
            configuracao.stop_workers(wait=True)
        if self.pagamento is not None:
            self.pagamento.parar_workers()
        if self.app_payment is not None:
            self.app_payment.parar_espera()
        telemetry_service = getattr(self, "telemetry_service", None)
        if telemetry_service is not None:
            telemetry_service.stop()
        inactivity_monitor = getattr(self, "inactivity_monitor", None)
        if inactivity_monitor is not None:
            inactivity_monitor.stop()
        if self.terminal is not None:
            self.terminal.timer_foco.stop()
            self.terminal.listener.stop()
        if self.sync_service is not None:
            self.sync_service.stop()
        if self.socket is not None:
            self.socket.stop()
        internet_monitor = getattr(self, "internet_monitor", None)
        if internet_monitor is not None:
            internet_monitor.stop()

    def keyPressEvent(self, event):
        if event.key() == Qt.Key_Escape:
            event.accept()
            return
        super().keyPressEvent(event)

    def reset_compra(self, outcome="cancelled"):
        if self.pagamento is not None:
            self.pagamento.parar_espera()
        if self.app_payment is not None:
            self.app_payment.parar_espera()
        if self.terminal is not None:
            self.terminal.set_checkout_interactions_enabled(False)
            self.terminal.liberar_tela()
        if outcome == "finalized":
            self.compra_session.finish()
        else:
            self.compra_session.cancel()
        self._expiring_checkout_generation = None

    # -----------------------------
    # HELPERS
    # -----------------------------
    def setCurrentWidget(self, widget):
        if (
            widget is self.terminal
            and self.compra_session.payment_in_flight
        ):
            self.pagamento.mostrar_reconciliacao_pendente(origin="HOME_GUARD")
            return
        if (
            widget is self.terminal
            and self.compra_session.started_at is not None
            and not self.compra_session.active
        ):
            if (
                self.compra_session.payment_in_flight
                or self.compra_session.order_id
                or self.compra_session.cart_id
            ):
                self.pagamento.mostrar_reconciliacao_pendente()
            else:
                self.stacked_widget.setCurrentWidget(self.welcome)
            return
        if widget is self.terminal:
            self._set_checkout_interactions_enabled(True)
        if (
            self.stacked_widget.currentWidget() is self.configuracao
            and widget is not self.configuracao
        ):
            self.configuracao.encerrar_sessao()
        self.stacked_widget.setCurrentWidget(widget)

    def currentWidget(self):
        return self.stacked_widget.currentWidget()

    def show_no_internet_popup(self):
        if self.no_internet_popup is not None:
            return  # já está aberto

        self.no_internet_popup = QMessageBox(self)
        self.no_internet_popup.setWindowTitle("Sem Internet")
        self.no_internet_popup.setText(
            "Conexão perdida.\nO sistema está aguardando internet voltar."
        )
        self.no_internet_popup.setIcon(QMessageBox.Critical)
        self.no_internet_popup.setStandardButtons(QMessageBox.NoButton)
        self.no_internet_popup.setStyleSheet(Theme.component_stylesheet())

        self.no_internet_popup.open()

    def close_no_internet_popup(self):
        if self.no_internet_popup is not None:
            self.no_internet_popup.close()
            self.no_internet_popup = None

    def resizeEvent(self, event):
        super().resizeEvent(event)

        if hasattr(self, "offline_overlay"):
            self.offline_overlay.resize(self.size())

    def refresh_display_geometry(self):
        QTimer.singleShot(250, self._refresh_display_geometry)

    def _refresh_display_geometry(self):
        # Reavalia retrato/paisagem caso o compositor ainda não tenha avisado.
        layout_profile.refresh()
        if IS_PRODUCTION:
            self.showFullScreen()
        else:
            self.showNormal()
            self.setFixedSize(1024, 600)
        self.central_widget.updateGeometry()
        self.stacked_widget.updateGeometry()
        current = self.stacked_widget.currentWidget()
        if current is not None:
            current.updateGeometry()


def present_main_window(window, production=IS_PRODUCTION):
    """Aplica explicitamente o contrato de janela para dev ou kiosk."""
    # Antes do show, para registrar também o primeiro tamanho (BUG-066).
    window.geometry_logger = WindowGeometryLogger(window, kiosk=production)
    if production:
        window.showFullScreen()
    else:
        window.setFixedSize(1024, 600)
        window.show()
