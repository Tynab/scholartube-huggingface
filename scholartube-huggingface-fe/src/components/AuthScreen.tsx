"use client";

import { AlertCircle, BookOpen, Brain, GraduationCap, Loader2, LogIn, UserPlus, UserRound } from "lucide-react";
import { FormEvent, useState } from "react";

import { Metric } from "@/components/ui";
import type { AuthLoginPayload, AuthRegisterPayload } from "@/types/api";

/** Demo credentials are only shown and prefilled when NEXT_PUBLIC_DEMO_MODE=true. */
const DEMO_MODE = process.env.NEXT_PUBLIC_DEMO_MODE === "true";
const DEMO_PASSWORD = "Demo@12345";
const DEMO_ACCOUNTS = ["student@scholartube.edu", "admin@scholartube.edu", "khoa.pham@scholartube.edu"];

interface AuthScreenProps {
  busy: boolean;
  error: string | null;
  onLogin: (payload: AuthLoginPayload) => Promise<void>;
  onRegister: (payload: AuthRegisterPayload) => Promise<void>;
}

export function AuthScreen({ busy, error, onLogin, onRegister }: AuthScreenProps) {
  const [mode, setMode] = useState<"login" | "register">("login");
  const [name, setName] = useState("");
  const [email, setEmail] = useState(DEMO_MODE ? DEMO_ACCOUNTS[0] : "");
  const [password, setPassword] = useState(DEMO_MODE ? DEMO_PASSWORD : "");
  const isRegistering = mode === "register";

  async function handleSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (isRegistering) {
      await onRegister({ name: name.trim(), email: email.trim(), password });
    } else {
      await onLogin({ email: email.trim(), password });
    }
  }

  return (
    <main className="authShell">
      <section className="authHero">
        <div className="authHeader">
          <p className="eyebrow">AI-powered course marketplace</p>
          <h1>ScholarTube Edu</h1>
          <p>
            Đăng nhập để vào lớp học, theo dõi progress, xem video học thuật và dùng AI tạo summary, key concepts,
            flashcards theo từng bài giảng.
          </p>
          <div className="heroStats authStats">
            <Metric icon={<BookOpen size={16} />} label="Catalog" value="Python, ML/DL, CV, NLP" />
            <Metric icon={<Brain size={16} />} label="AI Study" value="Summary + Concepts" />
            <Metric icon={<GraduationCap size={16} />} label="Progress" value="Enrollment tracking" />
          </div>
        </div>

        <div className="authCard panel">
          <div className="authCardHeader">
            <span className="authIcon">
              <UserRound size={22} />
            </span>
            <div>
              <p className="eyebrow">Account</p>
              <h2>{isRegistering ? "Create your account" : "Login to continue"}</h2>
            </div>
          </div>

          <form className="authBox authBoxLarge" onSubmit={(event) => void handleSubmit(event)}>
            <div className="authModeRow" role="tablist" aria-label="Account mode">
              <button className={mode === "login" ? "active" : ""} type="button" role="tab" aria-selected={mode === "login"} onClick={() => setMode("login")}>
                <LogIn size={15} />
                Login
              </button>
              <button
                className={mode === "register" ? "active" : ""}
                type="button"
                role="tab"
                aria-selected={mode === "register"}
                onClick={() => setMode("register")}
              >
                <UserPlus size={15} />
                Register
              </button>
            </div>

            <div className="authFields authFieldsLarge">
              {isRegistering ? (
                <input value={name} onChange={(event) => setName(event.target.value)} placeholder="Full name" aria-label="Full name" autoComplete="name" minLength={2} required />
              ) : null}
              <input
                value={email}
                onChange={(event) => setEmail(event.target.value)}
                placeholder="Email"
                aria-label="Email"
                type="email"
                autoComplete="email"
                required
              />
              <input
                value={password}
                onChange={(event) => setPassword(event.target.value)}
                placeholder="Password"
                aria-label="Password"
                type="password"
                autoComplete={isRegistering ? "new-password" : "current-password"}
                minLength={8}
                required
              />
              {isRegistering ? <p className="mutedCopy">Tài khoản mới là học viên. Admin có thể cấp quyền giảng viên.</p> : null}
              <button className="primaryButton small" type="submit" disabled={busy}>
                {busy ? <Loader2 className="spin" size={17} /> : isRegistering ? <UserPlus size={17} /> : <LogIn size={17} />}
                {isRegistering ? "Create account" : "Login"}
              </button>
            </div>
          </form>

          {DEMO_MODE ? (
            <div className="authDemoBox">
              <strong>Demo accounts</strong>
              {DEMO_ACCOUNTS.map((account) => (
                <span key={account}>
                  {account} / {DEMO_PASSWORD}
                </span>
              ))}
            </div>
          ) : null}
        </div>
      </section>

      {error ? (
        <div className="notice errorNotice authNotice" role="alert">
          <AlertCircle size={18} />
          <span>{error}</span>
        </div>
      ) : null}
    </main>
  );
}
