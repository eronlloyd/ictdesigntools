"""Affine transforms for drawings, in the SVG convention: x to the right, y down, and a point
mapped as ``(a*x + c*y + e, b*x + d*y + f)``."""

import math
from dataclasses import dataclass


@dataclass(frozen=True, slots=True)
class Transform:
    a: float = 1.0
    b: float = 0.0
    c: float = 0.0
    d: float = 1.0
    e: float = 0.0
    f: float = 0.0

    @staticmethod
    def translate(dx: float, dy: float = 0.0) -> Transform:
        return Transform(e=dx, f=dy)

    @staticmethod
    def rotate(degrees: float, cx: float = 0.0, cy: float = 0.0) -> Transform:
        """Counter-clockwise as seen on the page (y down), about (cx, cy)."""
        t = math.radians(-degrees)
        cos, sin = math.cos(t), math.sin(t)
        r = Transform(cos, sin, -sin, cos)
        if cx or cy:
            return Transform.translate(cx, cy) @ r @ Transform.translate(-cx, -cy)
        return r

    @staticmethod
    def scale(sx: float, sy: float | None = None) -> Transform:
        return Transform(sx, 0.0, 0.0, sx if sy is None else sy)

    @staticmethod
    def mirror_x() -> Transform:
        """Mirror left to right (about the y axis)."""
        return Transform(-1.0, 0.0, 0.0, 1.0)

    def __matmul__(self, other: Transform) -> Transform:
        """``self @ other`` applies ``other`` first, then ``self``."""
        return Transform(
            self.a * other.a + self.c * other.b,
            self.b * other.a + self.d * other.b,
            self.a * other.c + self.c * other.d,
            self.b * other.c + self.d * other.d,
            self.a * other.e + self.c * other.f + self.e,
            self.b * other.e + self.d * other.f + self.f,
        )

    def then(self, other: Transform) -> Transform:
        """This transform followed by ``other``: ``Transform.rotate(90).then(translate(5))``."""
        return other @ self

    def apply(self, x: float, y: float) -> tuple[float, float]:
        return self.a * x + self.c * y + self.e, self.b * x + self.d * y + self.f

    def vector(self, x: float, y: float) -> tuple[float, float]:
        """A direction, without the translation."""
        return self.a * x + self.c * y, self.b * x + self.d * y

    @property
    def is_identity(self) -> bool:
        return self == IDENTITY

    @property
    def determinant(self) -> float:
        return self.a * self.d - self.b * self.c

    @property
    def mirrored(self) -> bool:
        return self.determinant < 0

    @property
    def scale_factor(self) -> float:
        """How much lengths grow, for a similarity (uniform scale with rotation or mirror)."""
        return math.sqrt(abs(self.determinant))

    @property
    def is_similarity(self) -> bool:
        """True when circles stay circles: no shear or uneven scale."""
        return math.isclose(math.hypot(self.a, self.b), math.hypot(self.c, self.d),
                            rel_tol=1e-9) and math.isclose(self.a * self.c + self.b * self.d, 0,
                                                           abs_tol=1e-9)  # fmt: skip

    @property
    def rotation(self) -> float:
        """The page rotation of the x axis, in degrees counter-clockwise as seen on the page."""
        return -math.degrees(math.atan2(self.b, self.a))

    def svg(self) -> str:
        """The SVG ``transform`` attribute value."""
        if self.a == 1 and self.b == 0 and self.c == 0 and self.d == 1:
            return f"translate({_f(self.e)} {_f(self.f)})"
        return "matrix(" + " ".join(_f(v) for v in (self.a, self.b, self.c, self.d, self.e,
                                                     self.f)) + ")"  # fmt: skip


IDENTITY = Transform()


def translate(dx: float, dy: float = 0.0) -> Transform:
    return Transform.translate(dx, dy)


def rotate(degrees: float, cx: float = 0.0, cy: float = 0.0) -> Transform:
    return Transform.rotate(degrees, cx, cy)


def scale(sx: float, sy: float | None = None) -> Transform:
    return Transform.scale(sx, sy)


def _f(v: float) -> str:
    """A number for SVG and paths: up to four decimals, no trailing zeros."""
    text = f"{v:.4f}".rstrip("0").rstrip(".")
    return "0" if text in ("-0", "") else text
