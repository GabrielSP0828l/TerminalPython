"""Bloqueio de 401/403 confirmado se desfaz sozinho, sem perder pagamento."""
import os
import unittest
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from app247_terminal.application import MainWindow
from app247_terminal.services.backend_client import terminal_access_state


def host(**session):
    state = {"payment_in_flight": False, "order_id": None}
    state.update(session)
    return SimpleNamespace(
        _restore_device_access=lambda: MainWindow._restore_device_access(window),
        _last_access_probe=None,
        _startup_recovery_error=None,
        payment_configured=None,
        ACCESS_PROBE_INTERVAL_SECONDS=30,
        _check_terminal_lifecycle=MagicMock(),
        cadastro_terminal=SimpleNamespace(activation_timer=MagicMock()),
        terminal=object(),
        pagamento=MagicMock(),
        compra_session=SimpleNamespace(**state),
        reset_compra=MagicMock(),
        setCurrentWidget=MagicMock(),
        iniciar_operacao_terminal=MagicMock(),
        welcome=object(),
    )


window = None


class DeviceAccessRecoveryTest(unittest.TestCase):
    def setUp(self):
        terminal_access_state.set("AUTH_REQUIRED")

    def tearDown(self):
        terminal_access_state.set("OPERATIONAL")

    def build(self, **session):
        global window
        window = host(**session)
        return window

    def test_active_bootstrap_releases_terminal_to_welcome(self):
        app = self.build()
        MainWindow._handle_lifecycle_response(app, {"state": "ACTIVE"}, "ACCESS_RECOVERY")
        self.assertEqual("OPERATIONAL", terminal_access_state.get())
        app.cadastro_terminal.activation_timer.stop.assert_called_once()
        app.reset_compra.assert_called_once_with(outcome="cancelled")
        app.setCurrentWidget.assert_called_once_with(app.welcome)

    def test_active_payment_goes_to_reconciliation_not_to_reset(self):
        app = self.build(order_id="order-1")
        MainWindow._handle_lifecycle_response(app, {"state": "ACTIVE"}, "ACCESS_RECOVERY")
        self.assertEqual("OPERATIONAL", terminal_access_state.get())
        app.pagamento.mostrar_reconciliacao_pendente.assert_called_once_with(
            origin="ACCESS_RECOVERY"
        )
        app.reset_compra.assert_not_called()

    def test_failed_or_disabled_bootstrap_keeps_terminal_blocked(self):
        for response in (None, {"state": "DISABLED"}, {"state": "UNACTIVATED"}):
            with self.subTest(response=response):
                app = self.build()
                MainWindow._handle_lifecycle_response(app, response, "ACCESS_RECOVERY")
                self.assertEqual("AUTH_REQUIRED", terminal_access_state.get())
                app.setCurrentWidget.assert_not_called()

    def test_operational_terminal_ignores_periodic_bootstrap(self):
        terminal_access_state.set("OPERATIONAL")
        app = self.build()
        MainWindow._handle_lifecycle_response(app, {"state": "ACTIVE"}, "PERIODIC_BOOTSTRAP")
        app.reset_compra.assert_not_called()
        app.setCurrentWidget.assert_not_called()

    def test_probe_is_rate_limited(self):
        app = self.build()
        with patch("app247_terminal.application.time.monotonic") as clock:
            clock.return_value = 100.0
            MainWindow._probe_device_access(app)
            clock.return_value = 129.0
            MainWindow._probe_device_access(app)
            self.assertEqual(1, app._check_terminal_lifecycle.call_count)
            clock.return_value = 130.0
            MainWindow._probe_device_access(app)
            self.assertEqual(2, app._check_terminal_lifecycle.call_count)

    def test_probe_is_skipped_during_local_state_recovery(self):
        app = self.build()
        app._startup_recovery_error = "SQLITE_INTEGRITY_FAILED"
        MainWindow._probe_device_access(app)
        app._check_terminal_lifecycle.assert_not_called()

    def test_repairing_same_terminal_releases_operation_in_place(self):
        app = self.build()
        app.encerrar_terminal = MagicMock()
        MainWindow.concluir_reprovisionamento(app, "terminal-a", "terminal-a")
        self.assertEqual("OPERATIONAL", terminal_access_state.get())
        app.setCurrentWidget.assert_called_once_with(app.welcome)
        app.encerrar_terminal.assert_not_called()

    def test_repairing_other_terminal_restarts_process(self):
        app = self.build()
        app._restart_requested = False
        app.RESTART_NOTICE_MS = 4000
        app.encerrar_terminal = MagicMock()
        with patch("app247_terminal.application.QTimer") as timer:
            MainWindow.concluir_reprovisionamento(app, "terminal-a", "terminal-b")
        self.assertTrue(app._restart_requested)
        # Fecha depois do aviso "Ativado como …"; o systemd reabre.
        timer.singleShot.assert_called_once_with(4000, app.encerrar_terminal)
        app.setCurrentWidget.assert_not_called()


class PendingPaymentReprovisioningTest(unittest.TestCase):
    def setUp(self):
        terminal_access_state.set("AUTH_REQUIRED")
        self.addCleanup(terminal_access_state.set, "OPERATIONAL")

    def host(self, terminal_id="terminal-a"):
        cadastro = MagicMock()
        cadastro.activation_timer.isActive.return_value = False
        stacked = MagicMock()
        stacked.currentWidget.return_value = object()
        return SimpleNamespace(
            current_terminal_id=lambda: terminal_id,
            cadastro_terminal=cadastro,
            stacked_widget=stacked,
            identity_recovery_screen=object(),
            _show_identity_recovery=MagicMock(),
        )

    def test_shows_qr_requiring_same_terminal(self):
        app = self.host()
        with patch("app247_terminal.application.QTimer"):
            MainWindow._mostrar_reprovisionamento_com_pagamento(app)
        app.cadastro_terminal.exigir_mesmo_terminal.assert_called_once_with("terminal-a")
        app.cadastro_terminal.activation_timer.start.assert_called_once()
        app.stacked_widget.setCurrentWidget.assert_called_once_with(app.cadastro_terminal)

    def test_unknown_terminal_stays_blocked(self):
        app = self.host(terminal_id=None)
        MainWindow._mostrar_reprovisionamento_com_pagamento(app)
        app._show_identity_recovery.assert_called_once_with(blocked=True)
        app.cadastro_terminal.exigir_mesmo_terminal.assert_not_called()
        app.stacked_widget.setCurrentWidget.assert_called_once_with(
            app.identity_recovery_screen
        )


class SaleAvailabilityTest(unittest.TestCase):
    def host(self, payment_configured=None, active_products=None, with_sync=True):
        return SimpleNamespace(
            payment_configured=payment_configured,
            sync_service=(
                SimpleNamespace(active_products=active_products) if with_sync else None
            ),
            _sale_unavailable_reasons=(),
            welcome=MagicMock(),
            _motivos_venda_indisponivel=lambda: MainWindow._motivos_venda_indisponivel(app),
        )

    def evaluate(self, **kwargs):
        global app
        app = self.host(**kwargs)
        MainWindow._atualizar_disponibilidade_venda(app)
        return app

    def test_unknown_state_keeps_sale_available(self):
        for kwargs in ({}, {"with_sync": False}):
            with self.subTest(**kwargs):
                app = self.evaluate(**kwargs)
                app.welcome.definir_venda_disponivel.assert_called_once_with(True)

    def test_missing_card_reader_or_empty_catalog_blocks_sale(self):
        for kwargs, reasons in (
            ({"payment_configured": False, "active_products": 5}, ("PAYMENT_NOT_CONFIGURED",)),
            ({"payment_configured": True, "active_products": 0}, ("EMPTY_CATALOG",)),
            ({"payment_configured": False, "active_products": 0},
             ("PAYMENT_NOT_CONFIGURED", "EMPTY_CATALOG")),
        ):
            with self.subTest(reasons=reasons):
                app = self.evaluate(**kwargs)
                app.welcome.definir_venda_disponivel.assert_called_once_with(False)
                self.assertEqual(reasons, app._sale_unavailable_reasons)


app = None


if __name__ == "__main__":
    unittest.main()
