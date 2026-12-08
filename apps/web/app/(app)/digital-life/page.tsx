import { ModuleDashboard, SimplePage } from "@/components/module-dashboard";
import { requireSession } from "@/components/domain-page";
import { ReportView } from "@/components/report-view";

export const dynamic = "force-dynamic";

export default async function DigitalLifePage() {
  await requireSession();
  return (
    <SimplePage title="Digital Life" description="Devices, apps, software, accounts metadata, cloud, domains, websites, servers, dev environments, subscriptions. No raw secrets stored.">
      <ModuleDashboard title="Devices" apiPath="/api/v1/digital-life/devices" titleField="name" fields={[{ name: "name", label: "Device", required: true }, { name: "device_type", label: "Type" }, { name: "os", label: "OS" }]} />
      <ModuleDashboard title="Applications" apiPath="/api/v1/digital-life/applications" titleField="name" fields={[{ name: "name", label: "App", required: true }, { name: "vendor", label: "Vendor" }, { name: "version", label: "Version" }]} />
      <ModuleDashboard title="Software inventory" apiPath="/api/v1/digital-life/software" titleField="name" fields={[{ name: "name", label: "Software", required: true }, { name: "version", label: "Version" }]} />
      <ModuleDashboard title="Accounts metadata" apiPath="/api/v1/digital-life/accounts" titleField="service_name" fields={[{ name: "service_name", label: "Service", required: true }, { name: "account_label", label: "Label" }, { name: "two_factor_enabled", label: "2FA", type: "boolean" }]} />
      <ModuleDashboard title="Cloud resources" apiPath="/api/v1/digital-life/cloud" titleField="name" fields={[{ name: "name", label: "Resource", required: true }, { name: "provider", label: "Provider" }, { name: "resource_type", label: "Type" }, { name: "region", label: "Region" }]} />
      <ModuleDashboard title="Domains" apiPath="/api/v1/digital-life/domains" titleField="domain" fields={[{ name: "domain", label: "Domain", required: true }, { name: "registrar", label: "Registrar" }, { name: "expires_on", label: "Expires", type: "date" }]} />
      <ModuleDashboard title="Websites" apiPath="/api/v1/digital-life/websites" titleField="name" fields={[{ name: "name", label: "Website", required: true }, { name: "url", label: "URL" }]} />
      <ModuleDashboard title="Servers" apiPath="/api/v1/digital-life/servers" titleField="name" fields={[{ name: "name", label: "Server", required: true }, { name: "os", label: "OS" }, { name: "environment", label: "Environment" }]} />
      <ModuleDashboard title="Development environments" apiPath="/api/v1/digital-life/dev-environments" titleField="name" fields={[{ name: "name", label: "Environment", required: true }, { name: "environment_type", label: "Type" }]} />
      <ModuleDashboard title="Subscriptions" apiPath="/api/v1/digital-life/subscriptions" titleField="name" fields={[{ name: "name", label: "Subscription", required: true }, { name: "amount", label: "Amount", type: "number" }, { name: "billing_cycle", label: "Cycle" }, { name: "next_renewal", label: "Renewal", type: "date" }]} />
      <ReportView title="Digital ecosystem status" path="/api/v1/analytics/digital-ecosystem-status" />
    </SimplePage>
  );
}
