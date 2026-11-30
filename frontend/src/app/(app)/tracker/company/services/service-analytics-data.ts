import type { Service } from "./page";

export type ServicePoint = {
  date: string;
  counterpartyId: number;
  counterparty: string;
  procedure: string;
  cents: bigint;
};

export type ServiceAnalyticsData = {
  points: ServicePoint[];
  unallocatedCents: bigint;
  unallocatedCount: number;
  undatedCents: bigint;
  undatedCount: number;
};

function toCents(value: string) {
  const match = /^(\d+)(?:\.(\d{1,2}))?$/.exec(value);
  if (!match) throw new Error(`Invalid receipt amount: ${value}`);
  return BigInt(match[1]) * BigInt(100) + BigInt((match[2] || "").padEnd(2, "0"));
}

export function serviceAnalytics(services: Service[]): ServiceAnalyticsData {
  const grouped = new Map<string, ServicePoint>();
  let unallocatedCents = BigInt(0);
  let unallocatedCount = 0;
  let undatedCents = BigInt(0);
  let undatedCount = 0;
  for (const service of services) {
    const procedures = new Map(service.procedures.map((procedure) => [procedure.id, procedure.description]));
    for (const receipt of service.receipts) {
      if (!receipt.allocations.length) {
        unallocatedCount += 1;
        unallocatedCents += toCents(receipt.amount);
        continue;
      }
      if (!receipt.paymentDate) {
        undatedCount += 1;
        undatedCents += toCents(receipt.amount);
        continue;
      }
      for (const allocation of receipt.allocations) {
        const procedure = procedures.get(allocation.procedure);
        if (!procedure) throw new Error("Receipt allocation refers to an unknown procedure.");
        const key = JSON.stringify([receipt.paymentDate, service.counterpartyId, procedure]);
        const existing = grouped.get(key);
        if (existing) {
          existing.cents += toCents(allocation.amount);
        } else {
          grouped.set(key, {
            date: receipt.paymentDate,
            counterpartyId: service.counterpartyId,
            counterparty: service.counterparty,
            procedure,
            cents: toCents(allocation.amount),
          });
        }
      }
    }
    for (const receipt of service.invoiceReceipts || []) {
      if (!receipt.paymentDate) {
        undatedCount += 1;
        undatedCents += receipt.allocations.reduce((sum, allocation) => sum + toCents(allocation.amount), BigInt(0));
        continue;
      }
      for (const allocation of receipt.allocations) {
        const procedure = procedures.get(allocation.procedure);
        if (!procedure) throw new Error("Invoice allocation refers to an unknown procedure.");
        const key = JSON.stringify([receipt.paymentDate, service.counterpartyId, procedure]);
        const existing = grouped.get(key);
        if (existing) existing.cents += toCents(allocation.amount);
        else grouped.set(key, { date: receipt.paymentDate, counterpartyId: service.counterpartyId, counterparty: service.counterparty, procedure, cents: toCents(allocation.amount) });
      }
    }
  }
  return {
    points: [...grouped.values()].sort((a, b) =>
      a.date.localeCompare(b.date) || a.counterparty.localeCompare(b.counterparty, "pt-PT") || a.counterpartyId - b.counterpartyId || a.procedure.localeCompare(b.procedure, "pt-PT"),
    ),
    unallocatedCents, unallocatedCount, undatedCents, undatedCount,
  };
}

export function filterServicePoints(points: ServicePoint[], procedures: Set<string>, clients: Set<string>, dates: Set<string>) {
  return points.filter((point) =>
    (!procedures.size || procedures.has(point.procedure))
    && (!clients.size || clients.has(String(point.counterpartyId)))
    && (!dates.size || dates.has(point.date)),
  );
}

export function formatServiceAmount(cents: bigint, language: string) {
  const locale = language === "pt" ? "pt-PT" : "en";
  const integer = new Intl.NumberFormat(locale).format(cents / BigInt(100));
  return `${integer}${language === "pt" ? "," : "."}${String(cents % BigInt(100)).padStart(2, "0")} €`;
}
