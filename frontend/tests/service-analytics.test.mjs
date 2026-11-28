import assert from "node:assert/strict";
import test from "node:test";
import { filterServicePoints, formatServiceAmount, serviceAnalytics } from "../src/app/(app)/tracker/company/services/service-analytics-data.ts";
import { matchingProcedures, surgicalProcedures } from "../src/app/(app)/tracker/company/services/procedure-catalog.ts";

test("procedure search matches partial text without accents and includes custom names", () => {
  const options = [...surgicalProcedures, "Consulta própria"];
  assert.ok(matchingProcedures(options, "JOELHO").includes("Substituição da articulação do joelho"));
  assert.deepEqual(matchingProcedures(options, "consulta PROPRIA"), ["Consulta própria"]);
  assert.deepEqual(matchingProcedures(options, "procedimento que não existe"), []);
});

test("includes invoice receipts by payment date using allocated net amounts", () => {
  const data = serviceAnalytics([{
    counterpartyId: 1, counterparty: "Hospital",
    procedures: [{ id: 11, description: "Joelho" }],
    receipts: [{ paymentDate: "2025-08-01", amount: "5.00", allocations: [{ procedure: 11, amount: "5.00" }] }],
    invoiceReceipts: [{ paymentDate: "2025-08-01", allocations: [{ procedure: 11, amount: "65.00" }] }],
  }]);
  assert.deepEqual(data.points.map((point) => [point.date, point.procedure, point.cents]), [["2025-08-01", "Joelho", 7000n]]);
});

test("aggregates allocations without duplicating shared movements and reports excluded receipts", () => {
  const services = [
    {
      counterpartyId: 1, counterparty: "Hospital",
      procedures: [{ id: 11, description: "Joelho" }, { id: 12, description: "Mão" }],
      receipts: [
        { recordId: 1, paymentDate: "2025-02-01", amount: "0.30", allocations: [{ procedure: 11, amount: "0.10" }, { procedure: 12, amount: "0.20" }] },
        { recordId: 2, paymentDate: "2025-02-01", amount: "0.20", allocations: [{ procedure: 11, amount: "0.20" }] },
        { recordId: 3, paymentDate: "2025-02-02", amount: "20.00", allocations: [] },
        { recordId: 4, date: "2025-02-03", paymentDate: null, amount: "4.00", allocations: [{ procedure: 11, amount: "4.00" }] },
      ],
    },
    {
      counterpartyId: 2, counterparty: "Hospital",
      procedures: [{ id: 21, description: "Joelho" }],
      receipts: [{ recordId: 1, paymentDate: "2025-02-01", amount: "0.50", allocations: [{ procedure: 21, amount: "0.50" }] }],
    },
  ];
  const data = serviceAnalytics(services);
  assert.deepEqual(data.points.map((point) => [point.counterpartyId, point.procedure, point.cents]), [
    [1, "Joelho", 30n], [1, "Mão", 20n], [2, "Joelho", 50n],
  ]);
  assert.deepEqual([data.unallocatedCount, data.unallocatedCents, data.undatedCount, data.undatedCents], [1, 2000n, 1, 400n]);
  assert.deepEqual(filterServicePoints(data.points, new Set(["Joelho", "Mão"]), new Set(["2"]), new Set(["2025-02-01"])), [data.points[2]]);
  assert.equal(filterServicePoints(data.points, new Set(["Joelho"]), new Set(), new Set(["2025-02-02"])).length, 0);
  assert.equal(formatServiceAmount(1234567890123456789n, "pt"), "12 345 678 901 234 567,89 €");

  services[0].receipts[1].allocations = [{ procedure: 12, amount: "0.20" }];
  services[1].receipts = [];
  const corrected = serviceAnalytics(services);
  assert.deepEqual(corrected.points.map((point) => [point.procedure, point.cents]), [["Joelho", 10n], ["Mão", 40n]]);
});
