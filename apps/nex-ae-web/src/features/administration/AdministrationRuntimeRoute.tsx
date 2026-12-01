import { useOptionalInstalledRuntime } from "../../app/providers/RuntimeProvider";
import { PlatformAdministrationPage, TenantAdministrationPage } from "./AdministrationPage";

export function PlatformAdministrationRuntimeRoute() {
  const runtime = useOptionalInstalledRuntime();
  return <PlatformAdministrationPage client={runtime?.clients.administration ?? null} />;
}

export function TenantAdministrationRuntimeRoute() {
  const runtime = useOptionalInstalledRuntime();
  return <TenantAdministrationPage client={runtime?.clients.administration ?? null} />;
}
