import { describe, expect, it } from "vitest";
import { kilo } from "./format";
import { routeFromHash } from "./hooks/useHashRoute";

describe("routeFromHash", () => {
  it("opens the game list on #/games and the graph otherwise", () => {
    expect(routeFromHash("#/games")).toBe("games");
    expect(routeFromHash("#games")).toBe("games");
    expect(routeFromHash("#/games?x=1")).toBe("games");
    expect(routeFromHash("")).toBe("overlay");
    expect(routeFromHash("#/")).toBe("overlay");
    expect(routeFromHash("#/gamesx")).toBe("overlay");
  });
});

describe("kilo", () => {
  it("shortens gold amounts", () => {
    expect(kilo(12359)).toBe("12.4k");
    expect(kilo(950)).toBe("950");
  });
});
