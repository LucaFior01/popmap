import { geoAzimuthalEqualArea, geoEqualEarth, geoTransverseMercator } from "d3-geo";
import { describe, expect, it } from "vitest";
import {
  ENTER_SCALE,
  equivalentLevel,
  FULL_VIEW,
  handover,
  LEAVE_SCALE,
  matchView,
  nearestYear,
  centreOf,
  middle,
  type Frame,
} from "./zoom";

const WORLD_FRAME: Frame = { width: 600, height: 340 };
const EUROPE_FRAME: Frame = { width: 600, height: 600 };
const world = () => geoEqualEarth().fitSize([WORLD_FRAME.width, WORLD_FRAME.height], { type: "Sphere" });
const europe = () =>
  geoAzimuthalEqualArea()
    .rotate([-10, -52])
    .fitExtent(
      [
        [12, 12],
        [588, 588],
      ],
      { type: "MultiPoint", coordinates: [[-10, 36], [-24, 66], [30, 71], [45, 41], [35, 34], [-9, 43]] },
    );

describe("matchView", () => {
  it("returns the same view for the same map", () => {
    const view = { k: 3, x: -500, y: -200 };
    const matched = matchView(world(), view, world(), middle(WORLD_FRAME));
    expect(matched?.k).toBeCloseTo(3, 6);
    expect(matched?.x).toBeCloseTo(-500, 4);
    expect(matched?.y).toBeCloseTo(-200, 4);
  });

  it("puts the same place at the same point of the screen", () => {
    const view = { k: 5, x: -1400, y: -300 };
    const from = centreOf(world(), view, WORLD_FRAME);
    const matched = matchView(world(), view, europe(), middle(WORLD_FRAME));
    expect(matched).not.toBeNull();
    // The world frame's middle, as a point of the Europe map.
    const to = centreOf(europe(), matched ?? FULL_VIEW, WORLD_FRAME);
    expect(to?.[0]).toBeCloseTo(from?.[0] ?? NaN, 6);
    expect(to?.[1]).toBeCloseTo(from?.[1] ?? NaN, 6);
  });

  it("there and back again gives the starting view", () => {
    const view = { k: 6, x: -1700, y: -350 };
    const there = matchView(world(), view, europe(), middle(WORLD_FRAME)) ?? FULL_VIEW;
    const back = matchView(europe(), there, world(), middle(WORLD_FRAME));
    // Within 0.2%: the measuring triangle is small, but not infinitely small.
    expect(Math.abs((back?.k ?? 0) / 6 - 1)).toBeLessThan(0.002);
    expect(Math.abs((back?.x ?? 0) + 1700)).toBeLessThan(5);
  });

  it("returns null when the centre is off the globe", () => {
    expect(matchView(world(), { k: 1, x: 2000, y: 0 }, europe(), middle(WORLD_FRAME))).toBeNull();
  });

  it("works with Italy's transverse Mercator", () => {
    const italy = geoTransverseMercator().rotate([-12.5, -42]).fitSize([600, 720], {
      type: "MultiPoint",
      coordinates: [[6.6, 36.6], [18.5, 47.1]],
    });
    const matched = matchView(italy, FULL_VIEW, europe(), [300, 360]);
    expect(matched?.k).toBeGreaterThan(2); // Italy fills the frame: Europe zoomed in
  });
});

describe("handover", () => {
  const scale = (k: number) => () => k;

  it("enters the child map inside its area once it is large enough", () => {
    expect(handover("world", { k: 5, x: 0, y: 0 }, [10, 50], scale(ENTER_SCALE))).toBe("europe");
    expect(handover("world", { k: 5, x: 0, y: 0 }, [10, 50], scale(ENTER_SCALE - 0.01))).toBeNull();
    expect(handover("europe", { k: 3, x: 0, y: 0 }, [12, 42], scale(1))).toBe("italy");
  });

  it("does not enter outside the child's area", () => {
    expect(handover("world", { k: 5, x: 0, y: 0 }, [100, 30], scale(2))).toBeNull();
    expect(handover("europe", { k: 3, x: 0, y: 0 }, [2, 48], scale(2))).toBeNull();
  });

  it("leaves for the parent when zoomed out, but not from the world", () => {
    expect(handover("italy", { k: LEAVE_SCALE - 0.01, x: 0, y: 0 }, [12, 42], scale(0))).toBe("europe");
    expect(handover("europe", { k: LEAVE_SCALE - 0.01, x: 0, y: 0 }, [10, 50], scale(0))).toBe("world");
    expect(handover("world", { k: 0.5, x: 0, y: 0 }, [10, 50], scale(0))).toBeNull();
  });

  it("leaves a gap between entering and leaving, so the page cannot flicker", () => {
    expect(LEAVE_SCALE).toBeLessThan(ENTER_SCALE);
  });
});

describe("levels and years across maps", () => {
  it("maps Italian levels to NUTS and back", () => {
    expect(equivalentLevel("province", ["country", "nuts2", "nuts3"])).toBe("nuts3");
    expect(equivalentLevel("nuts2", ["region", "province"])).toBe("region");
    expect(equivalentLevel("country", ["country"])).toBe("country");
    expect(equivalentLevel("nuts3", ["country"])).toBeUndefined();
  });

  it("finds the nearest year", () => {
    expect(nearestYear(1950, [2014, 2015])).toBe(2014);
    expect(nearestYear(2026, [2014, 2025])).toBe(2025);
    expect(nearestYear(1955, [1951, 1961])).toBe(1951);
  });
});
