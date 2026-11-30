import { useState } from "react";
import type { Champion } from "../types";

/** Data Dragon portrait, or the champion's initials when offline or the image fails. */
export function ChampionIcon({ champion, highlight = false }: { champion: Champion; highlight?: boolean }) {
  const [failed, setFailed] = useState(false);
  const className = `champ${highlight ? " you" : ""}`;
  if (!champion.icon || failed) {
    return (
      <span className={`${className} initials`} title={champion.name}>
        {champion.name.slice(0, 2)}
      </span>
    );
  }
  return (
    <img className={className} src={champion.icon} alt={champion.name} title={champion.name}
         width={28} height={28} loading="lazy" onError={() => setFailed(true)} />
  );
}
