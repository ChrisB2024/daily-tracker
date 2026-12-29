import { useEffect, useState } from "react";
import { checkSession, onSessionExpired, signIn, signOut } from "./api";
import Dashboard from "./components/Dashboard";

const params = new URLSearchParams(window.location.search);
const destination = params.get("view") === "week-graph" ? "week_graph" : "today";
const callbackErrors = new Map([
  ["invalid_request", "This sign-in request expired. Start again."],
  ["sign_in_failed", "Google sign-in failed. Try again."],
  ["account_denied", "This Google account does not have access."],
]);
const callbackError = callbackErrors.get(params.get("auth_error"));

export default function App() {
  const [status, setStatus] = useState("loading");
  const [message, setMessage] = useState(callbackError || "");
  const [busy, setBusy] = useState(false);

  useEffect(() => {
    let active = true;
    const unsubscribe = onSessionExpired(() => {
      setStatus("signed-out");
      setMessage("Your session expired. Sign in again.");
    });
    checkSession()
      .then((signedIn) => {
        if (active) setStatus(signedIn ? "signed-in" : "signed-out");
      })
      .catch((error) => {
        if (active) {
          setStatus("error");
          setMessage(error.message);
        }
      });
    return () => {
      active = false;
      unsubscribe();
    };
  }, []);

  async function handleSignIn() {
    setBusy(true);
    setMessage("");
    try {
      await signIn(destination);
    } catch (error) {
      setMessage(error.message);
      setBusy(false);
    }
  }

  async function handleSignOut() {
    setBusy(true);
    setMessage("");
    try {
      await signOut();
      setStatus("signed-out");
      setMessage("");
    } catch (error) {
      setMessage(error.message);
    } finally {
      setBusy(false);
    }
  }

  if (status === "signed-in") {
    return (
      <>
        <div className="auth-toolbar">
          {message && <p role="alert">{message}</p>}
          <button type="button" onClick={handleSignOut} disabled={busy}>Sign out</button>
        </div>
        <Dashboard />
      </>
    );
  }

  return (
    <main className="auth-screen">
      <h1>Daily Tracker</h1>
      {message && <p role="alert">{message}</p>}
      {status === "loading" && <p role="status">Checking session…</p>}
      {status === "error" && <button onClick={() => window.location.reload()}>Retry</button>}
      {status === "signed-out" && (
        <button type="button" onClick={handleSignIn} disabled={busy}>
          {busy ? "Opening Google…" : "Sign in with Google"}
        </button>
      )}
    </main>
  );
}
