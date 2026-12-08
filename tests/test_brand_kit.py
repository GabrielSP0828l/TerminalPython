import os
import unittest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PyQt5.QtCore import Qt
from PyQt5.QtTest import QTest
from PyQt5.QtWidgets import QApplication, QLabel, QStackedWidget, QWidget

from app247_terminal.ui.brand import BrandLoader, BrandLogo, FadeStackedWidget, flash
from app247_terminal.ui.styles.tokens import Motion


class BrandKitTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def test_logo_renders_and_only_animates_while_visible(self):
        logo = BrandLogo(animated=True)
        logo.resize(200, 200)
        self.assertFalse(logo.is_running)
        logo.show()
        self.app.processEvents()
        self.assertTrue(logo.is_running)
        image = logo.grab().toImage()
        self.assertGreater(image.pixelColor(100, 100).alpha(), 0)
        logo.hide()
        self.assertFalse(logo.is_running)

    def test_logo_pulse_keeps_the_original_curve(self):
        period = Motion.LOGO_PULSE
        self.assertEqual(0, BrandLogo.pulse_at(0))
        self.assertEqual(BrandLogo.STEPS // 2, BrandLogo.pulse_at(period // 4))
        self.assertEqual(BrandLogo.STEPS, BrandLogo.pulse_at(period // 2))
        self.assertEqual(0, BrandLogo.pulse_at(period))
        # O timer nunca deixa o pulso pular mais de um degrau entre disparos.
        steps = [BrandLogo.pulse_at(ms) for ms in range(0, period, BrandLogo.TICK_MS)]
        self.assertLessEqual(max(abs(a - b) for a, b in zip(steps, steps[1:])), 1)

    def test_logo_paints_cached_frames_without_rescaling(self):
        """MEL-039: o pulso no Bem-vindo não reescala o PNG a cada quadro."""
        logo = BrandLogo()
        logo.resize(300, 240)
        logo.show()
        self.app.processEvents()
        self.addCleanup(logo.deleteLater)
        steps = range(BrandLogo.STEPS + 1)
        for step in steps:
            logo._step = step
            logo.grab()
        cached = {step: frame.cacheKey() for step, frame in logo._frames.items()}
        for step in steps:
            logo._step = step
            logo.grab()
        # Mesmos quadros: a segunda volta do pulso não escalou nada de novo.
        self.assertEqual(cached, {s: f.cacheKey() for s, f in logo._frames.items()})
        self.assertEqual(len(steps), len(logo._frames))
        self.assertGreater(logo._frames[BrandLogo.STEPS].width(), logo._frames[0].width())
        self.assertLessEqual(logo._frames[BrandLogo.STEPS].width(), 300)

        logo.resize(200, 160)
        self.assertEqual({}, logo._frames)

    def test_animated_logo_paints_opaque_over_captured_card(self):
        """MEL-039: o pulso não faz o Qt repintar o cartão atrás do logo."""
        page = QWidget()
        page.setStyleSheet("background: #102030;")
        page.setAttribute(Qt.WA_StyledBackground, True)
        page.resize(300, 300)
        logo = BrandLogo(animated=True, parent=page)
        logo.setGeometry(50, 50, 200, 160)
        self.addCleanup(page.deleteLater)
        page.show()
        QTest.qWait(50)

        self.assertTrue(logo.has_backdrop)
        self.assertTrue(logo.testAttribute(Qt.WA_OpaquePaintEvent))
        corner = logo.grab().toImage().pixelColor(0, 0)
        self.assertEqual((0x10, 0x20, 0x30, 255),
                         (corner.red(), corner.green(), corner.blue(), corner.alpha()))

        logo.move(60, 60)
        self.assertFalse(logo.has_backdrop)
        QTest.qWait(50)
        self.assertTrue(logo.has_backdrop)

        page.hide()
        self.assertFalse(logo.has_backdrop)

    def test_logo_without_opaque_background_stays_transparent(self):
        stack = QStackedWidget()
        page = QWidget()  # página sem fundo próprio: nada opaco para fotografar
        stack.addWidget(page)
        stack.resize(300, 300)
        logo = BrandLogo(animated=True, parent=page)
        logo.setGeometry(50, 50, 200, 160)
        self.addCleanup(stack.deleteLater)
        stack.show()
        QTest.qWait(50)
        self.assertFalse(logo.has_backdrop)
        self.assertFalse(logo.testAttribute(Qt.WA_OpaquePaintEvent))

    def test_static_logo_never_starts_a_timer(self):
        logo = BrandLogo()
        logo.show()
        self.app.processEvents()
        self.assertFalse(logo.is_running)

    def test_loader_stops_when_hidden(self):
        loader = BrandLoader()
        loader.show()
        self.app.processEvents()
        self.assertTrue(loader.is_running)
        loader.hide()
        self.assertFalse(loader.is_running)

    def test_page_switch_is_synchronous_and_overlay_ignores_touch(self):
        stack = FadeStackedWidget()
        first, second = QLabel("a"), QLabel("b")
        stack.addWidget(first)
        stack.addWidget(second)
        stack.resize(300, 300)
        stack.show()
        self.app.processEvents()
        stack.setCurrentWidget(second)
        self.assertIs(second, stack.currentWidget())
        self.assertEqual(2, stack.count())
        self.assertIs(second, stack.childAt(150, 150))
        QTest.qWait(Motion.BASE + 150)
        self.assertFalse(stack._snapshot.isVisible())

    def test_flash_removes_itself(self):
        card = QWidget()
        card.resize(200, 100)
        card.show()
        self.app.processEvents()
        flash(card, duration=50)
        self.assertEqual(1, len(card.findChildren(QWidget)))
        QTest.qWait(200)
        self.app.processEvents()
        self.assertEqual([], card.findChildren(QWidget))


if __name__ == "__main__":
    unittest.main()
