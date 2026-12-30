import { useState, type SubmitEvent } from "react";
import { Link } from "react-router";

import { useSetUpPassword } from "../api/queries";
import { Alert, Button, Card, ErrorAlert, Field, PageTitle, linkStyle } from "../components/ui";

export function PasswordSetupPage() {
  const setUp = useSetUpPassword();
  const [token, setToken] = useState("");
  const [password, setPassword] = useState("");
  const [repeated, setRepeated] = useState("");
  const [submitted, setSubmitted] = useState(false);

  const tooShort = password.length < 12 ? "Use at least 12 characters." : undefined;
  const different = password !== repeated ? "The passwords are not the same." : undefined;
  const submit = (event: SubmitEvent) => {
    event.preventDefault();
    setSubmitted(true);
    if (!tooShort && !different) setUp.mutate({ token: token.trim(), password });
  };
  return (
    <main className="mx-auto max-w-md px-4 py-16">
      <PageTitle title="Choose your password" />
      {setUp.isSuccess ? (
        <Alert kind="success">Your password is set. You can log in now.</Alert>
      ) : (
        <Card>
          <form onSubmit={submit} className="space-y-4">
            <Field label="One-time token" hint="You received it from an administrator.">
              {(props) => (
                <input
                  {...props}
                  required
                  autoComplete="off"
                  value={token}
                  onChange={(event) => setToken(event.target.value)}
                />
              )}
            </Field>
            <Field
              label="New password"
              hint="At least 12 characters."
              problem={submitted ? tooShort : undefined}
            >
              {(props) => (
                <input
                  {...props}
                  type="password"
                  autoComplete="new-password"
                  maxLength={128}
                  value={password}
                  onChange={(event) => setPassword(event.target.value)}
                />
              )}
            </Field>
            <Field label="Repeat the password" problem={submitted ? different : undefined}>
              {(props) => (
                <input
                  {...props}
                  type="password"
                  autoComplete="new-password"
                  value={repeated}
                  onChange={(event) => setRepeated(event.target.value)}
                />
              )}
            </Field>
            <ErrorAlert error={setUp.error} />
            <Button type="submit" disabled={setUp.isPending}>
              Set password
            </Button>
          </form>
        </Card>
      )}
      <Link to="/login" className={`text-sm ${linkStyle}`}>
        Go to login
      </Link>
    </main>
  );
}
