import { useEffect, useState } from "react";

export type Route = "overlay" | "games";

/** "#/games" -> "games"; anything else is the overlay. Hash routes need nothing from the server. */
export function routeFromHash(hash: string): Route {
  return hash.replace(/^#\/?/, "").split(/[/?]/)[0] === "games" ? "games" : "overlay";
}

export function useHashRoute(): Route {
  const [route, setRoute] = useState(() => routeFromHash(window.location.hash));

  useEffect(() => {
    const onChange = () => setRoute(routeFromHash(window.location.hash));
    window.addEventListener("hashchange", onChange);
    return () => window.removeEventListener("hashchange", onChange);
  }, []);

  return route;
}
