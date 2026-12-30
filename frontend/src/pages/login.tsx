import { useState, type SubmitEvent } from "react";
import { Link, Navigate, useLocation } from "react-router";

import { useCurrentUser, useLogin } from "../api/queries";
import { Button, Card, ErrorAlert, Field, Loaded, PageTitle, linkStyle } from "../components/ui";

export function LoginPage() {
  const location = useLocation();
  const login = useLogin();
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");

  const submit = (event: SubmitEvent) => {
    event.preventDefault();
    login.mutate({ email, password });
  };
  const state = location.state as { from?: string } | null;
  return (
    <main className="mx-auto max-w-md px-4 py-16">
      <Loaded query={useCurrentUser()}>
        {(me) =>
          me ? (
            <Navigate to={state?.from ?? "/"} replace />
          ) : (
            <>
              <PageTitle title="Log in" />
              <Card>
                <form onSubmit={submit} className="space-y-4">
                  <Field label="Email">
                    {(props) => (
                      <input
                        {...props}
                        type="email"
                        required
                        autoComplete="username"
                        value={email}
                        onChange={(event) => setEmail(event.target.value)}
                      />
                    )}
                  </Field>
                  <Field label="Password">
                    {(props) => (
                      <input
                        {...props}
                        type="password"
                        required
                        autoComplete="current-password"
                        value={password}
                        onChange={(event) => setPassword(event.target.value)}
                      />
                    )}
                  </Field>
                  <ErrorAlert error={login.error} />
                  <Button type="submit" disabled={login.isPending}>
                    {login.isPending ? "Logging in…" : "Log in"}
                  </Button>
                </form>
              </Card>
              <p className="text-sm">
                Did an administrator give you a one-time token?{" "}
                <Link to="/password-setup" className={linkStyle}>
                  Choose your password
                </Link>
              </p>
            </>
          )
        }
      </Loaded>
    </main>
  );
}
