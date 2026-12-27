"use client";

import { CheckCircle2, Circle, Clock, XCircle } from "lucide-react";
import type { OrderData, OrderStatus } from "@/lib/types";

interface TimelineStage {
  key: string;
  label: string;
  description: string;
  aliases: OrderStatus[];
}

const STANDARD_STAGES: TimelineStage[] = [
  {
    key: "ORDER_PLACED",
    label: "Order Placed",
    description: "Confirmed and sent to kitchen",
    aliases: ["PLACED", "ORDER_PLACED"],
  },
  {
    key: "ORDER_ACCEPTED",
    label: "Order Accepted",
    description: "Restaurant acknowledged your order",
    aliases: ["ACCEPTED", "ORDER_ACCEPTED"],
  },
  {
    key: "PREPARING",
    label: "Preparing",
    description: "Freshly cooking in the kitchen",
    aliases: ["PREPARING"],
  },
  {
    key: "PACKED",
    label: "Packed",
    description: "Sealed cleanly for dispatch",
    aliases: ["PACKED"],
  },
  {
    key: "READY_FOR_PICKUP",
    label: "Ready for Pickup",
    description: "Awaiting handoff at restaurant counter",
    aliases: ["READY_FOR_PICKUP"],
  },
  {
    key: "OUT_FOR_DELIVERY",
    label: "Out for Delivery",
    description: "On the way to your delivery address",
    aliases: ["OUT_FOR_DELIVERY"],
  },
  {
    key: "DELIVERED",
    label: "Delivered",
    description: "Order completed",
    aliases: ["DELIVERED"],
  },
];

const EXCEPTION_LABELS: Partial<Record<OrderStatus, { label: string; desc: string }>> = {
  CANCELLED: {
    label: "Cancelled",
    desc: "Order was cancelled before preparation began.",
  },
  REJECTED: {
    label: "Rejected by Restaurant",
    desc: "Kitchen could not fulfill this order.",
  },
  DELIVERY_FAILED: {
    label: "Delivery Failed",
    desc: "Delivery attempt could not be completed.",
  },
};

const NEXT_LABEL: Partial<Record<OrderStatus, string>> = {
  ORDER_ACCEPTED: "Accept Order",
  ACCEPTED: "Accept (Legacy)",
  PREPARING: "Mark Preparing",
  PACKED: "Mark Packed",
  READY_FOR_PICKUP: "Ready for Pickup",
  OUT_FOR_DELIVERY: "Out for Delivery",
  DELIVERED: "Mark Delivered",
  REJECTED: "Reject Order",
  DELIVERY_FAILED: "Mark Delivery Failed",
};

function formatTime(iso?: string): string | null {
  if (!iso) return null;
  const date = new Date(iso);
  if (Number.isNaN(date.getTime())) return null;
  return date.toLocaleString([], {
    month: "short",
    day: "numeric",
    hour: "2-digit",
    minute: "2-digit",
  });
}

export function OrderTimeline({
  order,
  busy,
  onTransition,
}: {
  order: OrderData;
  busy: boolean;
  onTransition: (nextStatus: OrderStatus) => void;
}) {
  const eventByStage = new Map<string, { at: string; note: string | null }>();
  for (const ev of order.events) {
    const stage = STANDARD_STAGES.find((s) =>
      s.aliases.includes(ev.to_status as OrderStatus)
    );
    if (stage) {
      eventByStage.set(stage.key, { at: ev.created_at, note: ev.note });
    }
  }

  const currentStageIdx = STANDARD_STAGES.findIndex((s) =>
    s.aliases.includes(order.status)
  );
  const isException = order.status in EXCEPTION_LABELS;
  const exceptionInfo = EXCEPTION_LABELS[order.status];
  const latestExceptionEvent = isException
    ? [...order.events].reverse().find((e) => e.to_status === order.status)
    : undefined;

  // Prefer extended ORDER_ACCEPTED when both legacy ACCEPTED & ORDER_ACCEPTED are present
  const operatorActions = (order.allowed_next_statuses || []).filter(
    (st) => st !== "CANCELLED" && !(st === "ACCEPTED" && order.allowed_next_statuses?.includes("ORDER_ACCEPTED"))
  );

  return (
    <div className="space-y-4">
      {isException && exceptionInfo && (
        <div className="flex items-start gap-2.5 rounded-2xl border border-nonveg/30 bg-red-50 p-3">
          <XCircle size={18} className="mt-0.5 shrink-0 text-nonveg" />
          <div className="min-w-0 flex-1">
            <div className="flex items-baseline justify-between gap-2">
              <p className="font-heading text-sm font-bold text-nonveg">
                {exceptionInfo.label}
              </p>
              {latestExceptionEvent && (
                <span className="text-[11px] text-nonveg tabular-nums">
                  {formatTime(latestExceptionEvent.created_at)}
                </span>
              )}
            </div>
            <p className="mt-0.5 text-xs text-ink">
              {latestExceptionEvent?.note || exceptionInfo.desc}
            </p>
          </div>
        </div>
      )}

      <ol className="space-y-3" aria-label="Order lifecycle timeline">
        {STANDARD_STAGES.map((stage, idx) => {
          const ev = eventByStage.get(stage.key);
          const isCompleted =
            ev !== undefined &&
            (isException || currentStageIdx > idx || order.status === "DELIVERED");
          const isCurrent = !isException && currentStageIdx === idx && order.status !== "DELIVERED";
          const timestamp = formatTime(ev?.at);

          return (
            <li key={stage.key} className="flex items-start gap-3">
              <div className="mt-0.5 shrink-0">
                {isCompleted ? (
                  <CheckCircle2 size={18} className="text-veg" />
                ) : isCurrent ? (
                  <Clock size={18} className="text-accent" />
                ) : (
                  <Circle size={18} className="text-border" />
                )}
              </div>
              <div className="min-w-0 flex-1 border-b border-border/60 pb-2.5 last:border-b-0 last:pb-0">
                <div className="flex items-baseline justify-between gap-2">
                  <span
                    className={`text-sm font-semibold ${
                      isCurrent
                        ? "text-accent"
                        : isCompleted
                          ? "text-ink"
                          : "text-muted"
                    }`}
                  >
                    {stage.label}
                  </span>
                  <span className="text-[11px] text-muted tabular-nums">
                    {timestamp || (isCurrent ? "Current" : "Pending")}
                  </span>
                </div>
                <p className="mt-0.5 text-xs text-muted">
                  {ev?.note || stage.description}
                </p>
              </div>
            </li>
          );
        })}
      </ol>

      {operatorActions.length > 0 && (
        <div className="rounded-xl border border-border bg-canvas p-3">
          <p className="text-[11px] font-semibold uppercase tracking-wide text-muted">
            Kitchen / Delivery Demo Controls
          </p>
          <p className="mt-0.5 text-[11px] text-muted">
            Advance order status through verified backend transitions (never auto-advances on a timer).
          </p>
          <div className="mt-2.5 flex flex-wrap gap-2">
            {operatorActions.map((st) => {
              const isNegative = st === "REJECTED" || st === "DELIVERY_FAILED";
              return (
                <button
                  key={st}
                  type="button"
                  disabled={busy}
                  onClick={() => onTransition(st)}
                  className={`rounded-lg border px-2.5 py-1.5 text-xs font-medium transition-transform active:scale-[0.98] disabled:opacity-50 ${
                    isNegative
                      ? "border-nonveg/40 bg-red-50 text-nonveg"
                      : "border-border bg-surface text-ink hover:border-ink"
                  }`}
                >
                  {NEXT_LABEL[st] || st}
                </button>
              );
            })}
          </div>
        </div>
      )}
    </div>
  );
}
