import { useEffect, useMemo, useState } from "react";
import { defaultRoute, navigationItems } from "./navigation";

function readRoute(): string {
  const candidate = window.location.hash.replace(/^#/, "") || defaultRoute;
  return navigationItems.some((item) => item.path === candidate) ? candidate : defaultRoute;
}

export function useHashRoute() {
  const [route, setRoute] = useState(readRoute);

  useEffect(() => {
    const onHashChange = () => setRoute(readRoute());
    window.addEventListener("hashchange", onHashChange);
    return () => window.removeEventListener("hashchange", onHashChange);
  }, []);

  const currentItem = useMemo(
    () => navigationItems.find((item) => item.path === route) ?? navigationItems[0],
    [route],
  );

  const navigate = (path: string) => {
    if (path === route) return;
    window.location.hash = path;
  };

  return { route, currentItem, navigate };
}
