import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import MagicMock, patch

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PyQt5.QtWidgets import QApplication

from app247_terminal.services.backend_client import terminal_access_state
from app247_terminal.services.terminal_auth import TerminalCredentialStore
from app247_terminal.ui import texts
from app247_terminal.ui.screens import terminal_registration
from app247_terminal.ui.screens.terminal_registration import ActivationCheckThread

DEVICE = {"serialNumber": "serial-a", "macAddress": "aa:bb", "ipAddress": "10.0.0.2"}
START = {
    "pairingToken": "tpt_secret", "code": "K7Q4-MZ8P",
    "qrPayload": "APP247-PAIR:K7Q4-MZ8P", "expiresAt": "2026-10-20T12:15:00Z",
}
PAIRED = {
    "status": "PAIRED", "terminalId": "terminal-a", "serialNumber": "serial-a",
    "ativo": True, "activated": True, "credential": "tdc_individual", "credentialVersion": 1,
}


class Response:
    def __init__(self, status_code, payload):
        self.status_code = status_code
        self._payload = payload

    def json(self):
        return self._payload


class Session:
    def __init__(self, *responses):
        self.responses = list(responses)
        self.urls = []

    def post(self, url, **kwargs):
        self.urls.append(url)
        return self.responses.pop(0)

    get = post


class ActivationPairingFlowTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.store = TerminalCredentialStore(Path(directory.name) / "credential")
        for target, value in (
            ("API_URL", "http://backend"),
            ("TerminalCredentialStore", lambda: self.store),
        ):
            patcher = patch.object(terminal_registration, target, value)
            patcher.start()
            self.addCleanup(patcher.stop)
        self.events = {"pairing": [], "activation": [], "status": []}

    def _thread(self, session):
        thread = ActivationCheckThread(DEVICE, lifecycle_api=MagicMock(), session=session)
        thread.pairing_changed.connect(self.events["pairing"].append)
        thread.activation_found.connect(self.events["activation"].append)
        thread.status_changed.connect(lambda message, error: self.events["status"].append(message))
        return thread

    def test_shows_code_then_installs_credential_after_approval(self):
        session = Session(
            Response(201, START),
            Response(200, {"status": "PENDING"}),
            Response(200, PAIRED),
        )
        thread = self._thread(session)

        thread.run()
        self.assertEqual([{"code": "K7Q4-MZ8P", "qrPayload": "APP247-PAIR:K7Q4-MZ8P"}],
                         self.events["pairing"])
        self.assertEqual([], self.events["activation"])
        self.assertIsNone(self.store.load())

        thread.run()
        self.assertEqual("tdc_individual", self.store.load())
        self.assertEqual("terminal-a", self.events["activation"][0]["terminalId"])
        self.assertEqual(None, self.events["pairing"][-1])
        self.assertEqual(
            ["http://backend/terminal/pairing", "http://backend/terminal/pairing/claim",
             "http://backend/terminal/pairing/claim"],
            session.urls,
        )

    def test_expired_code_is_replaced_on_next_check(self):
        session = Session(
            Response(201, START),
            Response(410, {"code": "PAIRING_EXPIRED"}),
            Response(201, dict(START, code="ABCD-EFGH", qrPayload="APP247-PAIR:ABCD-EFGH")),
            Response(200, {"status": "PENDING"}),
        )
        thread = self._thread(session)

        thread.run()
        self.assertIsNone(thread.pairing)
        thread.run()

        self.assertEqual("ABCD-EFGH", self.events["pairing"][-1]["code"])

    def test_renews_code_before_backend_expires_it(self):
        session = Session(
            Response(201, START), Response(200, {"status": "PENDING"}),
            Response(201, dict(START, code="ABCD-EFGH", qrPayload="APP247-PAIR:ABCD-EFGH")),
            Response(200, {"status": "PENDING"}),
        )
        thread = self._thread(session)

        thread.run()
        thread.pairing_deadline = 0
        thread.run()

        self.assertEqual("ABCD-EFGH", self.events["pairing"][-1]["code"])

    def test_with_credential_only_checks_activation_by_serial(self):
        self.store.install("tdc_existing")
        session = Session(Response(200, {"terminalId": "terminal-a", "activated": True}))

        self._thread(session).run()

        self.assertEqual(["http://backend/terminal/serial/serial-a"], session.urls)
        self.assertEqual("terminal-a", self.events["activation"][0]["terminalId"])
        self.assertEqual([], self.events["pairing"])

    def test_revoked_credential_shows_new_code_and_replaces_it(self):
        # Tela travada em "Credencial revogada": sem QR o admin não tinha como
        # reprovisionar. Com 401 confirmado, o Terminal pareia de novo.
        self.store.install("tdc_revoked")
        terminal_access_state.set("AUTH_REQUIRED")
        self.addCleanup(terminal_access_state.set, "OPERATIONAL")
        session = Session(
            Response(201, START),
            Response(200, {"status": "PENDING"}),
            Response(200, PAIRED),
        )
        thread = self._thread(session)

        thread.run()
        self.assertEqual("K7Q4-MZ8P", self.events["pairing"][0]["code"])
        # Enquanto o admin não aprova, a credencial atual fica intacta.
        self.assertEqual("tdc_revoked", self.store.load())
        # Mesmo texto que a janela mantém na tela, para a faixa não piscar.
        self.assertEqual([texts.ACTIVATION_CREDENTIAL_REVOKED], self.events["status"])

        thread.run()
        self.assertEqual("tdc_individual", self.store.load())
        self.assertEqual("terminal-a", self.events["activation"][0]["terminalId"])
        self.assertNotIn("http://backend/terminal/serial/serial-a", session.urls)

    def test_revoked_credential_is_logged_once_while_waiting(self):
        self.store.install("tdc_revoked")
        terminal_access_state.set("AUTH_REQUIRED")
        self.addCleanup(terminal_access_state.set, "OPERATIONAL")
        session = Session(
            Response(201, START),
            Response(200, {"status": "PENDING"}),
            Response(200, {"status": "PENDING"}),
            Response(200, {"status": "PENDING"}),
        )
        thread = self._thread(session)

        with self.assertLogs(terminal_registration.logger, "WARNING") as logs:
            for _ in range(3):
                thread.run()

        revoked = [line for line in logs.output if "credencial recusada" in line]
        self.assertEqual(1, len(revoked))

    def test_unreadable_credential_also_pairs_again(self):
        self.store.install("tdc_existing")
        os.chmod(self.store.path, 0o644)
        session = Session(Response(201, START), Response(200, {"status": "PENDING"}))

        self._thread(session).run()

        self.assertEqual("K7Q4-MZ8P", self.events["pairing"][0]["code"])

    def test_screen_keeps_polling_for_new_code_when_credential_revoked(self):
        terminal_access_state.set("AUTH_REQUIRED")
        self.addCleanup(terminal_access_state.set, "OPERATIONAL")
        screen = MagicMock()
        screen.activation_worker.isRunning.return_value = False
        with patch.object(terminal_registration.Terminal, "is_activated", return_value=True):
            terminal_registration.CadastroTerminalScreen.verificar_ativacao(screen)
        screen.activation_worker.start.assert_called_once()
        screen.parent_app.iniciar_operacao_terminal.assert_not_called()

    def test_screen_stays_blocked_without_permission(self):
        terminal_access_state.set("FORBIDDEN")
        self.addCleanup(terminal_access_state.set, "OPERATIONAL")
        screen = MagicMock()
        terminal_registration.CadastroTerminalScreen.verificar_ativacao(screen)
        screen.activation_worker.start.assert_not_called()

    def test_pending_payment_refuses_code_approved_for_other_terminal(self):
        # Compra pendente do terminal-a: aprovar o código no terminal-b deixaria a
        # compra sem quem a reconcilie. A credencial recebida não é instalada.
        self.store.install("tdc_revoked")
        terminal_access_state.set("AUTH_REQUIRED")
        self.addCleanup(terminal_access_state.set, "OPERATIONAL")
        session = Session(
            Response(201, START),
            Response(200, dict(PAIRED, terminalId="terminal-b")),
        )
        thread = self._thread(session)
        thread.expected_terminal_id = "terminal-a"

        thread.run()

        self.assertEqual("tdc_revoked", self.store.load())
        self.assertEqual([], self.events["activation"])
        self.assertIsNone(thread.pairing)
        self.assertIsNone(self.events["pairing"][-1])
        self.assertEqual(texts.ACTIVATION_WRONG_TERMINAL, self.events["status"][-1])

    def test_pending_payment_accepts_same_terminal(self):
        session = Session(Response(201, START), Response(200, PAIRED))
        thread = self._thread(session)
        thread.expected_terminal_id = "terminal-a"

        thread.run()

        self.assertEqual("tdc_individual", self.store.load())
        self.assertEqual("terminal-a", self.events["activation"][0]["terminalId"])

    def test_paired_response_carries_terminal_and_condominium_names(self):
        session = Session(
            Response(201, START),
            Response(200, dict(PAIRED, terminalNome="Totem Portaria",
                               condominioNome="Residencial Sol")),
        )
        self._thread(session).run()

        activation = self.events["activation"][0]
        self.assertEqual("Totem Portaria", activation["nome"])
        self.assertEqual("Residencial Sol", activation["condominioNome"])
        self.assertEqual(
            "Ativado como Totem Portaria · Residencial Sol",
            texts.activation_done(activation["nome"], activation["condominioNome"]),
        )
        # Backend antigo, sem os nomes: mensagem genérica.
        self.assertEqual("Terminal ativado com sucesso.", texts.activation_done(None, None))

    def test_offline_backend_keeps_waiting(self):
        class Offline:
            def post(self, *args, **kwargs):
                raise terminal_registration.requests.ConnectionError("offline")

        self._thread(Offline()).run()

        self.assertIn("Sem conexão com o servidor. Tentando novamente...", self.events["status"])
        self.assertIsNone(self.store.load())


if __name__ == "__main__":
    unittest.main()
