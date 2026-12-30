import { Link, Outlet } from "react-router";

import { useCurrentUser, useLogout } from "../api/queries";
import { Button, ErrorAlert } from "../components/ui";

export function AccountBar() {
  const { data: me } = useCurrentUser();
  const logout = useLogout();
  return (
    <>
      <header className="border-b border-slate-200 bg-white">
        <div className="mx-auto flex max-w-6xl flex-wrap items-center justify-between gap-3 px-4 py-3">
          <Link to="/" className="flex items-center gap-2 font-semibold">
            <img src="/icon.svg" alt="" className="size-7" />
            ConfigMesh
          </Link>
          <div className="flex items-center gap-3 text-sm">
            <span className="break-all">{me?.user.display_name}</span>
            <Button tone="secondary" disabled={logout.isPending} onClick={() => logout.mutate()}>
              Log out
            </Button>
          </div>
        </div>
      </header>
      <main className="mx-auto max-w-6xl px-4 py-6">
        {logout.error && <p className="text-sm font-medium">You are still logged in.</p>}
        <ErrorAlert error={logout.error} />
        <Outlet />
      </main>
    </>
  );
}
