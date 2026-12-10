"""The flow-based cartogram of Gastner, Seguy and More (2018), on a grid (ADR 0028).

The idea, in one paragraph. Spread each unit's population evenly over its
area: that gives a population density on a grid of square cells. Now let
the population flow from crowded cells to empty ones, the way heat or ink
diffuses, until the density is the same everywhere. Every point of the map
moves with the flow, carried by the velocity

    v = -grad(rho) / rho

(the flux of people divided by their density). When the density is even,
every unit covers an area proportional to its population, and because the
flow is smooth, neighbours stay attached: the map is contiguous.

Diffusion has a closed form in the cosine basis (the discrete cosine
transform, DCT): the cosine wave with wave numbers (kx, ky) fades as
exp(-(kx^2 + ky^2) t). So the density at any time t costs one inverse DCT,
with no stepping of the diffusion itself; only the points are stepped. That
is what makes the method fast compared with Gastner and Newman (2004).

Reference: M. T. Gastner, V. Seguy and P. More, "Fast flow-based algorithm
for creating density-equalizing map projections", PNAS 115 (10), 2018,
https://doi.org/10.1073/pnas.1712674115.

Coordinates here are grid coordinates: x from 0 to nx and y from 0 to ny,
in cells; the centre of cell (row j, column i) is (i + 0.5, j + 0.5).
"""

import numpy as np
from numpy.typing import NDArray
from scipy import fft, ndimage

Grid = NDArray[np.float64]  # shape (ny, nx)
Points = NDArray[np.float64]  # shape (n, 2): x, y in grid coordinates

# When to stop: the slowest cosine wave has faded to this share of its start.
REMAINING = 1e-4
# Largest step, as a distance in cells that the fastest point may move.
MAX_STEP_CELLS = 0.5
# First time step, and how much it may grow after an accepted step.
FIRST_DT = 1e-2
GROWTH = 1.2


class Diffusion:
    """The density at any time t, and the velocity it implies, for one starting density."""

    def __init__(self, density: Grid) -> None:
        if np.any(density <= 0):
            raise ValueError("density must be positive everywhere (the sea gets the mean)")
        self.shape = density.shape
        # Cosine coefficients of the starting density. "ortho" makes the
        # transform and its inverse exact mirrors of each other.
        self.coefficients = fft.dctn(density, type=2, norm="ortho")
        ny, nx = self.shape
        ky = np.pi * np.arange(ny) / ny
        kx = np.pi * np.arange(nx) / nx
        self.k_squared = ky[:, None] ** 2 + kx[None, :] ** 2
        # The slowest wave that fades (the constant term never does).
        self.slowest = float(min(kx[1] ** 2, ky[1] ** 2))

    def density(self, t: float) -> Grid:
        """The density after diffusing for time t."""
        faded = self.coefficients * np.exp(-self.k_squared * t)
        result: Grid = fft.idctn(faded, type=2, norm="ortho")
        return result

    def velocity(self, t: float) -> tuple[Grid, Grid]:
        """The velocity v = -grad(rho) / rho at every cell centre, at time t.

        The gradient is taken by central differences; at the edges of the
        grid it is one-sided, and the cosine basis already makes the flow
        across the outer edge zero.
        """
        rho = self.density(t)
        d_rho_dy, d_rho_dx = np.gradient(rho)
        return -d_rho_dx / rho, -d_rho_dy / rho

    def end_time(self) -> float:
        """The time by which every wave has faded to REMAINING of its start."""
        return float(-np.log(REMAINING) / self.slowest)


def sample(field: Grid, points: Points) -> NDArray[np.float64]:
    """The value of a cell-centred field at arbitrary points, by bilinear interpolation."""
    # map_coordinates counts in cell indices (row, column), with cell centres
    # at whole numbers, so shift by half a cell. Points beyond the outermost
    # centres take the edge value.
    rows = points[:, 1] - 0.5
    columns = points[:, 0] - 0.5
    values: NDArray[np.float64] = ndimage.map_coordinates(
        field, [rows, columns], order=1, mode="nearest"
    )
    return values


def point_velocity(diffusion: Diffusion, t: float, points: Points) -> Points:
    """The velocity of every point at time t."""
    vx, vy = diffusion.velocity(t)
    return np.column_stack([sample(vx, points), sample(vy, points)])


def flow(density: Grid, points: Points) -> Points:
    """Where every point ends up once the density has become even.

    Points are moved with the second-order Runge-Kutta (midpoint) rule: take
    the velocity at the start, go half a step, and use the velocity there for
    the whole step. The step grows while the motion is slow, and is cut so
    that no point moves more than MAX_STEP_CELLS at once, which keeps
    neighbouring points from crossing each other.
    """
    diffusion = Diffusion(density)
    end = diffusion.end_time()
    ny, nx = density.shape
    t = 0.0
    dt = FIRST_DT
    moved = points.copy()
    while t < end:
        v_start = point_velocity(diffusion, t, moved)
        fastest = float(np.max(np.hypot(v_start[:, 0], v_start[:, 1]), initial=0.0))
        if fastest * dt > MAX_STEP_CELLS:
            dt = MAX_STEP_CELLS / fastest
        middle = moved + 0.5 * dt * v_start
        v_middle = point_velocity(diffusion, t + 0.5 * dt, middle)
        moved = moved + dt * v_middle
        # The flow never leaves the grid; clipping only guards against rounding.
        np.clip(moved[:, 0], 0.0, nx, out=moved[:, 0])
        np.clip(moved[:, 1], 0.0, ny, out=moved[:, 1])
        t += dt
        dt *= GROWTH
    return moved


def blur(density: Grid, width_cells: float) -> Grid:
    """Smooth the starting density with a Gaussian of the given width.

    A unit's density jumps at its border. Blurring first spreads that jump
    over a few cells, so the velocity starts finite and the outlines come
    out smooth instead of jagged (Gastner, Seguy and More, section
    "Materials and methods").
    """
    if width_cells <= 0:
        return density
    blurred: Grid = ndimage.gaussian_filter(density, sigma=width_cells, mode="reflect")
    return blurred
