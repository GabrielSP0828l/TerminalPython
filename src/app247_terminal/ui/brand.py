"""Kit de identidade do 24/7 Terminal: logotipo, loader e microanimações.

Tudo aqui é pintado com QPainter sobre pixmaps em cache; nenhum efeito gráfico
(blur, sombra, QGraphicsOpacityEffect) é usado, por causa do Raspberry Pi.
Animações contínuas só rodam enquanto o widget está visível e nenhuma delas
captura toque ou foco: o leitor de código de barras nunca é interrompido.

``APP247_ANIMATIONS=0`` desliga todo o movimento sem alterar o layout.
"""

import logging
import math
import os

from PyQt5.QtCore import (
    QAbstractAnimation,
    QEasingCurve,
    QElapsedTimer,
    QPoint,
    QPointF,
    QPropertyAnimation,
    QRect,
    QRectF,
    QSize,
    Qt,
    QTimer,
    pyqtProperty,
)
from PyQt5.QtGui import QColor, QPainter, QPainterPath, QPen, QPixmap, QRegion
from PyQt5.QtWidgets import QStackedWidget, QWidget

from app247_terminal.ui.styles.tokens import Colors, Motion, Radius
from app247_terminal.utils.resources import image_path


logger = logging.getLogger(__name__)

LOGO_FILE = "logo.png"
# Área do PNG 1024×1024 que contém o desenho; o resto é margem transparente.
_LOGO_CONTENT = QRect(196, 206, 654, 530)
_LOGO_PULSE_GROWTH = 0.05
_logo_cache = None


def _has_transparency(pixmap):
    """Algum pixel não opaco? (cantos e centro bastam para fundos de cartão)."""
    image = pixmap.toImage()
    w, h = image.width() - 1, image.height() - 1
    points = ((0, 0), (w, 0), (0, h), (w, h), (w // 2, h // 2))
    return any(image.pixelColor(x, y).alpha() < 255 for x, y in points)


def _logo_pixmap():
    """Decodifica o PNG uma única vez; todas as instâncias dividem o recorte."""
    global _logo_cache
    if _logo_cache is None:
        try:
            _logo_cache = QPixmap(str(image_path(LOGO_FILE))).copy(_LOGO_CONTENT)
        except FileNotFoundError:
            logger.error("Logotipo ausente: %s", LOGO_FILE)
            _logo_cache = QPixmap()
    return _logo_cache


def animations_enabled():
    return os.environ.get("APP247_ANIMATIONS", "1") != "0"


def _loop(target, name, duration, parent):
    animation = QPropertyAnimation(target, name, parent)
    animation.setDuration(duration)
    animation.setLoopCount(-1)
    return animation


class BrandLogo(QWidget):
    """Logotipo oficial (PNG); com ``animated`` ele respira num pulso suave.

    O pulso é barato de propósito (MEL-039): o Bem-vindo fica na tela o dia
    todo. Um QTimer avança o pulso, em vez de uma animação a 60 Hz; cada um
    dos 17 degraus é escalado uma única vez; e o fundo atrás do logo é
    fotografado uma vez, para o logo pintar opaco e o Qt não repintar o cartão
    (gradiente e borda) a cada degrau. Logos estáticos continuam transparentes.
    """

    STEPS = 16
    # Mais rápido que um degrau por disparo, para não pular degraus no trecho
    # mais íngreme da curva (no máximo ~1,05 degrau a cada 50 ms).
    TICK_MS = Motion.LOGO_PULSE // (3 * STEPS)

    def __init__(self, animated=False, parent=None):
        super().__init__(parent)
        self._animated = bool(animated) and animations_enabled()
        self._step = 0
        self._frames = {}
        self._backdrop = None
        self._capturing = False
        self.setAttribute(Qt.WA_TransparentForMouseEvents, True)
        self._backdrop_timer = QTimer(self)
        self._backdrop_timer.setSingleShot(True)
        self._backdrop_timer.setInterval(0)
        self._backdrop_timer.timeout.connect(self._capture_backdrop)
        self._clock = QElapsedTimer()
        self._beat = QTimer(self)
        self._beat.setInterval(self.TICK_MS)
        self._beat.timeout.connect(self._advance)

    def sizeHint(self):
        return QSize(200, 160)

    def minimumSizeHint(self):
        return QSize(50, 40)

    @property
    def is_running(self):
        return self._beat.isActive()

    @property
    def pulse(self):
        return self._step / self.STEPS

    @classmethod
    def pulse_at(cls, elapsed_ms):
        """Mesma curva da animação anterior (InOutSine 0→1→0), em degraus."""
        phase = (elapsed_ms % Motion.LOGO_PULSE) / Motion.LOGO_PULSE
        return round((1 - math.cos(2 * math.pi * phase)) / 2 * cls.STEPS)

    def _advance(self):
        step = self.pulse_at(self._clock.elapsed())
        if step != self._step:
            self._step = step
            self.update()

    def showEvent(self, event):
        super().showEvent(event)
        if self._animated:
            self._clock.start()
            self._beat.start()
            self._schedule_backdrop()

    def hideEvent(self, event):
        super().hideEvent(event)
        self._beat.stop()
        self._step = 0
        self._drop_backdrop()

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self._frames = {}
        self._schedule_backdrop()

    def moveEvent(self, event):
        super().moveEvent(event)
        self._schedule_backdrop()

    @property
    def has_backdrop(self):
        return self._backdrop is not None

    def _schedule_backdrop(self):
        if not self._animated:
            return
        self._drop_backdrop()
        if self.isVisible():
            # Depois do layout assentar; até lá o logo pinta transparente.
            self._backdrop_timer.start()

    def _drop_backdrop(self):
        self._backdrop_timer.stop()
        self._backdrop = None
        self.setAttribute(Qt.WA_OpaquePaintEvent, False)

    def _page(self):
        """Ancestral logo abaixo da pilha de telas (ou a janela).

        Fotografar a partir da página deixa de fora o que a pilha põe por
        cima durante a transição (``_Snapshot``/``_Flash``).
        """
        widget = self
        while widget.parentWidget() is not None and not isinstance(
            widget.parentWidget(), QStackedWidget
        ):
            widget = widget.parentWidget()
        return widget

    def _capture_backdrop(self):
        if not self.isVisible() or self.width() <= 0 or self.height() <= 0:
            return
        page = self._page()
        backdrop = QPixmap(self.size())
        backdrop.fill(Qt.transparent)
        area = QRect(self.mapTo(page, QPoint(0, 0)), self.size())
        self._capturing = True
        try:
            page.render(
                backdrop, QPoint(), QRegion(area),
                # Só o que a página pinta de fato (o fundo QSS entra pelo
                # paintEvent); a cor padrão da paleta não está na tela.
                QWidget.RenderFlags(QWidget.DrawChildren),
            )
        finally:
            self._capturing = False
        if _has_transparency(backdrop):
            # Fundo não é opaco (sem cartão atrás): fica no modo transparente.
            return
        self._backdrop = backdrop
        self.setAttribute(Qt.WA_OpaquePaintEvent, True)
        self.update()

    def _frame(self, step):
        frame = self._frames.get(step)
        if frame is None:
            source = _logo_pixmap()
            # Reserva a folga do pulso para o desenho nunca ser cortado.
            factor = (1.0 + _LOGO_PULSE_GROWTH * step / self.STEPS) / (
                1.0 + _LOGO_PULSE_GROWTH
            )
            frame = source.scaled(
                self.size() * factor, Qt.KeepAspectRatio, Qt.SmoothTransformation
            )
            self._frames[step] = frame
        return frame

    def paintEvent(self, _event):
        if self._capturing or _logo_pixmap().isNull():
            return
        frame = self._frame(self._step)
        painter = QPainter(self)
        if self._backdrop is not None:
            painter.drawPixmap(0, 0, self._backdrop)
        # Mesma centralização de antes (meio do widget em ponto flutuante).
        painter.drawPixmap(
            QPointF(self.width() / 2 + (-frame.width() // 2),
                    self.height() / 2 + (-frame.height() // 2)),
            frame,
        )
        painter.end()


class BrandLoader(QWidget):
    """Indicador de espera: dois arcos, azul e laranja, em ciclo contínuo."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self._angle = 0.0
        self.setAttribute(Qt.WA_TransparentForMouseEvents, True)
        self._turn = _loop(self, b"angle", Motion.LOADER_TURN, self)
        self._turn.setStartValue(0.0)
        self._turn.setEndValue(360.0)

    def sizeHint(self):
        return QSize(96, 96)

    @property
    def is_running(self):
        return self._turn.state() == QAbstractAnimation.Running

    def _get_angle(self):
        return self._angle

    def _set_angle(self, value):
        value = round(value / 9) * 9
        if value != self._angle:
            self._angle = value
            self.update()

    angle = pyqtProperty(float, _get_angle, _set_angle)

    def showEvent(self, event):
        super().showEvent(event)
        if animations_enabled():
            self._turn.start()

    def hideEvent(self, event):
        super().hideEvent(event)
        self._turn.stop()

    def paintEvent(self, _event):
        side = min(self.width(), self.height())
        width = max(3.0, side * 0.1)
        rect = QRectF(
            (self.width() - side) / 2 + width,
            (self.height() - side) / 2 + width,
            side - 2 * width,
            side - 2 * width,
        )
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing)
        start = -self._angle
        for offset, color in ((0, Colors.BRAND_BLUE), (180, Colors.BRAND_ORANGE)):
            painter.setPen(QPen(QColor(color), width, Qt.SolidLine, Qt.RoundCap))
            painter.drawArc(rect, int((start + offset) * 16), 130 * 16)
        painter.end()


class AnimatedCheck(QWidget):
    """Confirmação desenhada em traço: círculo e depois o check."""

    def __init__(self, color, parent=None):
        super().__init__(parent)
        self._color = QColor(color)
        self._progress = 1.0
        self._draw = QPropertyAnimation(self, b"progress", self)
        self._draw.setDuration(Motion.SLOW + Motion.BASE)
        self._draw.setStartValue(0.0)
        self._draw.setEndValue(1.0)
        self._draw.setEasingCurve(QEasingCurve.OutCubic)

    def _get_progress(self):
        return self._progress

    def _set_progress(self, value):
        self._progress = value
        self.update()

    progress = pyqtProperty(float, _get_progress, _set_progress)

    def play(self):
        if animations_enabled():
            self._draw.stop()
            self._draw.start()
        else:
            self._set_progress(1.0)

    def paintEvent(self, _event):
        side = min(self.width(), self.height())
        width = max(4.0, side * 0.08)
        left = (self.width() - side) / 2
        top = (self.height() - side) / 2
        rect = QRectF(left + width, top + width, side - 2 * width, side - 2 * width)
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing)
        painter.setPen(
            QPen(self._color, width, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin)
        )
        ring = min(1.0, self._progress / 0.6)
        painter.drawArc(rect, 90 * 16, int(-360 * 16 * ring))
        mark = max(0.0, (self._progress - 0.5) / 0.5)
        if mark > 0:
            points = (
                (left + side * 0.30, top + side * 0.52),
                (left + side * 0.45, top + side * 0.66),
                (left + side * 0.71, top + side * 0.38),
            )
            first = math.hypot(points[1][0] - points[0][0], points[1][1] - points[0][1])
            second = math.hypot(points[2][0] - points[1][0], points[2][1] - points[1][1])
            drawn = mark * (first + second)
            path = QPainterPath()
            path.moveTo(*points[0])
            ratio = min(1.0, drawn / first)
            path.lineTo(
                points[0][0] + (points[1][0] - points[0][0]) * ratio,
                points[0][1] + (points[1][1] - points[0][1]) * ratio,
            )
            if drawn > first:
                ratio = (drawn - first) / second
                path.lineTo(
                    points[1][0] + (points[2][0] - points[1][0]) * ratio,
                    points[1][1] + (points[2][1] - points[1][1]) * ratio,
                )
            painter.drawPath(path)
        painter.end()


class _Fading(QWidget):
    """Camada que some sozinha; nunca recebe toque nem foco."""

    def __init__(self, parent, duration):
        super().__init__(parent)
        self._opacity = 1.0
        self.setAttribute(Qt.WA_TransparentForMouseEvents, True)
        self.setFocusPolicy(Qt.NoFocus)
        self._fade = QPropertyAnimation(self, b"opacity", self)
        self._fade.setDuration(duration)
        self._fade.setStartValue(1.0)
        self._fade.setEndValue(0.0)
        self._fade.setEasingCurve(QEasingCurve.OutCubic)
        self._fade.finished.connect(self._finished)

    def _get_opacity(self):
        return self._opacity

    def _set_opacity(self, value):
        self._opacity = value
        self.update()

    opacity = pyqtProperty(float, _get_opacity, _set_opacity)

    def _finished(self):
        self.hide()

    def play(self):
        self._fade.stop()
        self._set_opacity(1.0)
        self.show()
        self.raise_()
        self._fade.start()


class _Flash(_Fading):
    def __init__(self, parent, color, duration):
        super().__init__(parent, duration)
        self._color = QColor(color)
        self.setGeometry(parent.rect())

    def _finished(self):
        self.hide()
        self.deleteLater()

    def paintEvent(self, _event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing)
        painter.setOpacity(self._opacity)
        painter.setPen(QPen(self._color, 4))
        painter.setBrush(Qt.NoBrush)
        painter.drawRoundedRect(
            QRectF(self.rect()).adjusted(2, 2, -2, -2), Radius.CARD, Radius.CARD
        )
        painter.end()


def flash(widget, color=Colors.BRAND_ORANGE, duration=Motion.SLOW):
    """Contorno na cor da marca que some em ``duration`` ms sobre ``widget``."""
    if not animations_enabled() or not widget.isVisible():
        return
    _Flash(widget, color, duration).play()


def shake(widget, distance=10, duration=Motion.BASE):
    """Balanço horizontal curto; termina exatamente na posição do layout."""
    if not animations_enabled() or not widget.isVisible():
        return
    running = widget.findChild(QPropertyAnimation, "brandShake")
    if running is not None:
        return
    origin = widget.pos()
    animation = QPropertyAnimation(widget, b"pos", widget)
    animation.setObjectName("brandShake")
    animation.setDuration(duration)
    animation.setKeyValueAt(0.0, origin)
    for step, direction in ((0.2, -1), (0.4, 1), (0.6, -0.6), (0.8, 0.6)):
        animation.setKeyValueAt(step, origin + QPoint(int(distance * direction), 0))
    animation.setKeyValueAt(1.0, origin)
    animation.finished.connect(animation.deleteLater)
    animation.start()


class _Snapshot(_Fading):
    def __init__(self, parent):
        super().__init__(parent, Motion.BASE)
        self.pixmap = QPixmap()
        self.hide()

    def paintEvent(self, _event):
        painter = QPainter(self)
        painter.setOpacity(self._opacity)
        painter.drawPixmap(0, 0, self.pixmap)
        painter.end()


class FadeStackedWidget(QStackedWidget):
    """QStackedWidget cuja troca de página é imediata, com fade só visual.

    A página nova assume índice, foco e toque na mesma chamada; por cima dela
    uma captura da página anterior desaparece em ``Motion.BASE`` ms.
    """

    def __init__(self, parent=None):
        super().__init__(parent)
        self._snapshot = _Snapshot(self)

    def setCurrentIndex(self, index):
        self._capture(index)
        super().setCurrentIndex(index)

    def setCurrentWidget(self, widget):
        self._capture(self.indexOf(widget))
        super().setCurrentWidget(widget)

    def _capture(self, index):
        if (
            index < 0
            or index == self.currentIndex()
            or not animations_enabled()
            or not self.isVisible()
        ):
            return
        self._snapshot.pixmap = self.grab()
        self._snapshot.setGeometry(self.rect())
        self._snapshot.play()
