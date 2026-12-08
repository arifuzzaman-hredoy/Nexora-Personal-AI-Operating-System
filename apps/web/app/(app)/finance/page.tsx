import { ModuleDashboard, SimplePage } from "@/components/module-dashboard";
import { requireSession } from "@/components/domain-page";
import { ReportView } from "@/components/report-view";

export const dynamic = "force-dynamic";

export default async function FinancePage() {
  await requireSession();
  return (
    <SimplePage title="Finance" description="Manual income, expenses, budgets, savings, recurring, reports. No payments or autonomous transactions.">
      <ModuleDashboard title="Categories" apiPath="/api/v1/finance/categories" titleField="name" fields={[{ name: "name", label: "Category", required: true }, { name: "kind", label: "Kind", type: "select", options: ["income", "expense"] }]} />
      <ModuleDashboard title="Income" apiPath="/api/v1/finance/income" titleField="source" fields={[{ name: "source", label: "Source", required: true }, { name: "amount", label: "Amount", type: "number" }, { name: "occurred_on", label: "Date", type: "date" }]} />
      <ModuleDashboard title="Expenses" apiPath="/api/v1/finance/expenses" titleField="merchant" fields={[{ name: "merchant", label: "Merchant" }, { name: "amount", label: "Amount", type: "number" }, { name: "occurred_on", label: "Date", type: "date" }]} />
      <ModuleDashboard title="Budgets" apiPath="/api/v1/finance/budgets" titleField="name" fields={[{ name: "name", label: "Budget", required: true }, { name: "amount", label: "Amount", type: "number" }, { name: "period", label: "Period", type: "select", options: ["weekly", "monthly", "yearly"] }]} />
      <ModuleDashboard title="Savings goals" apiPath="/api/v1/finance/savings" titleField="name" fields={[{ name: "name", label: "Goal", required: true }, { name: "target_amount", label: "Target", type: "number" }, { name: "current_amount", label: "Current", type: "number" }]} />
      <ModuleDashboard title="Recurring expenses" apiPath="/api/v1/finance/recurring" titleField="name" fields={[{ name: "name", label: "Name", required: true }, { name: "amount", label: "Amount", type: "number" }, { name: "frequency", label: "Frequency", type: "select", options: ["weekly", "monthly", "yearly"] }, { name: "next_due", label: "Next due", type: "date" }]} />
      <ReportView title="Monthly summary" path="/api/v1/analytics/financial-summary" params={{ period: "monthly" }} />
    </SimplePage>
  );
}
