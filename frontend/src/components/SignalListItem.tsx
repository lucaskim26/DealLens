import type { TakeSignal } from "../types";
import { SIGNAL_STYLES } from "../lib/signalStyles";
import { formatNumber, formatTopicLabel } from "../lib/format";

export function SignalListItem({ signal }: { signal: TakeSignal }) {
  const style = SIGNAL_STYLES[signal.signal];

  return (
    <li className="flex items-start gap-3 py-3">
      <span className={`mt-1.5 h-2 w-2 shrink-0 rounded-full ${style.dot}`} />
      <div className="min-w-0">
        <p className="text-sm text-slate-800">{signal.headline}</p>
        <p className="mt-0.5 text-xs text-slate-400">
          {formatTopicLabel(signal.topic)} &middot; peso {formatNumber(signal.weight)}x
        </p>
      </div>
    </li>
  );
}
