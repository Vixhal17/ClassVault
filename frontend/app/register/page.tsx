"use client";

import * as React from "react";
import Link from "next/link";
import { useAuth } from "@/lib/auth";
import { Button } from "@/components/ui/button";
import { FormField } from "@/components/shared/FormField";
import { Loader2, Eye, EyeOff, Check } from "lucide-react";
import { cn } from "@/lib/utils";

export default function RegisterPage() {
  const { register } = useAuth();
  const [name, setName] = React.useState("");
  const [email, setEmail] = React.useState("");
  const [password, setPassword] = React.useState("");
  const [showPassword, setShowPassword] = React.useState(false);
  const [role, setRole] = React.useState<"student" | "teacher">("student");
  const [error, setError] = React.useState("");
  const [loading, setLoading] = React.useState(false);

  const hasMinLen = password.length >= 8;

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    setError("");

    if (!name.trim()) {
      setError("Enter your full name.");
      return;
    }
    if (!email.trim()) {
      setError("Enter your university email address.");
      return;
    }
    const emailRegex = /^[^\s@]+@[^\s@]+\.[^\s@]{2,}$/;
    if (!emailRegex.test(email.trim())) {
      setError("Enter a valid university email address such as name@university.edu.");
      return;
    }
    if (password.length < 8) {
      setError("Use at least 8 characters for your password.");
      return;
    }

    setLoading(true);
    try {
      await register(name, email, password, role);
    } catch (err: unknown) {
      if (err instanceof Error) {
        setError(err.message);
      } else {
        setError("Could not create account. Try again.");
      }
    } finally {
      setLoading(false);
    }
  };

  return (
    <div className="min-h-screen grid grid-cols-1 lg:grid-cols-12 bg-bg">
      {/* Editorial Ink Column */}
      <aside className="hidden lg:flex lg:col-span-5 flex-col justify-between bg-accent text-white px-12 py-12">
        <div className="flex items-center gap-2.5">
          <span className="h-5 w-0.5 bg-white/80" aria-hidden="true" />
          <span className="font-serif text-xl font-medium tracking-tight">ClassVault</span>
        </div>

        <div className="space-y-8 max-w-md">
          <h2 className="font-serif text-4xl font-normal leading-[1.15] tracking-tight text-white">
            One library for your syllabus, readings, and study notes.
          </h2>
          <p className="text-sm text-white/80 leading-relaxed max-w-sm">
            Students join courses using a 6-character code from their instructor. Professors organize units, upload PDFs, and approve enrollment requests.
          </p>

          <dl className="divide-y divide-white/20 border-t border-b border-white/20 text-sm">
            <div className="flex justify-between py-3 gap-4">
              <dt className="font-medium text-white">Students</dt>
              <dd className="text-white/75 text-right">Browse PDFs and ask questions</dd>
            </div>
            <div className="flex justify-between py-3 gap-4">
              <dt className="font-medium text-white">Professors</dt>
              <dd className="text-white/75 text-right">Curate units and manage rosters</dd>
            </div>
            <div className="flex justify-between py-3 gap-4">
              <dt className="font-medium text-white">Verification</dt>
              <dd className="text-white/75 text-right">Admin approves faculty sign-ups</dd>
            </div>
          </dl>
        </div>

        <p className="text-xs text-white/60">University course library</p>
      </aside>

      {/* Reading-Room Registration Column */}
      <main className="lg:col-span-7 flex items-center justify-center px-6 py-12 sm:px-12">
        <div className="w-full max-w-[400px] space-y-7">
          <div className="lg:hidden flex items-center gap-2.5 border-b border-border pb-4">
            <span className="h-5 w-0.5 bg-accent" aria-hidden="true" />
            <span className="font-serif text-xl font-medium tracking-tight text-text">ClassVault</span>
          </div>

          <header className="space-y-2">
            <h1 className="font-serif text-3xl font-medium tracking-tight text-text">
              Create account
            </h1>
            <p className="text-sm text-text-muted">
              Choose your role and register with your university email.
            </p>
          </header>

          {/* Underline Role Switch */}
          <div className="space-y-2">
            <div className="flex gap-8 border-b border-border">
              <button
                type="button"
                disabled={loading}
                onClick={() => setRole("student")}
                className={cn(
                  "pb-2.5 text-sm font-medium transition-colors border-b-2 -mb-px",
                  role === "student"
                    ? "text-accent border-accent"
                    : "text-text-muted border-transparent hover:text-text"
                )}
              >
                Student
              </button>
              <button
                type="button"
                disabled={loading}
                onClick={() => setRole("teacher")}
                className={cn(
                  "pb-2.5 text-sm font-medium transition-colors border-b-2 -mb-px",
                  role === "teacher"
                    ? "text-accent border-accent"
                    : "text-text-muted border-transparent hover:text-text"
                )}
              >
                Professor
              </button>
            </div>
            {role === "teacher" && (
              <p className="text-xs text-warning bg-warning-bg border border-warning/20 rounded px-3 py-2">
                Professor accounts stay pending until an administrator approves them.
              </p>
            )}
          </div>

          <form onSubmit={handleSubmit} className="space-y-4">
            <FormField
              label="Full name"
              type="text"
              value={name}
              onChange={(e) => setName(e.target.value)}
              disabled={loading}
              autoComplete="name"
              placeholder={role === "teacher" ? "Dr. Meera Nair" : "Aarav Sharma"}
              required
            />

            <FormField
              label="University email"
              type="email"
              value={email}
              onChange={(e) => setEmail(e.target.value)}
              disabled={loading}
              autoComplete="email"
              placeholder={role === "teacher" ? "meera.nair@university.edu" : "student@university.edu"}
              required
            />

            <div className="space-y-1.5">
              <div className="relative">
                <FormField
                  label="Password"
                  type={showPassword ? "text" : "password"}
                  value={password}
                  onChange={(e) => setPassword(e.target.value)}
                  disabled={loading}
                  autoComplete="new-password"
                  placeholder="At least 8 characters"
                  className="pr-10"
                  required
                />
                <button
                  type="button"
                  onClick={() => setShowPassword((prev) => !prev)}
                  aria-label={showPassword ? "Hide password" : "Show password"}
                  className="absolute right-2.5 top-[31px] text-text-muted hover:text-text transition-colors p-1"
                >
                  {showPassword ? (
                    <EyeOff className="h-4 w-4" strokeWidth={1.5} />
                  ) : (
                    <Eye className="h-4 w-4" strokeWidth={1.5} />
                  )}
                </button>
              </div>
              <div className="flex items-center gap-1.5 text-xs">
                <Check
                  className={cn("h-3.5 w-3.5", hasMinLen ? "text-success" : "text-text-muted")}
                  strokeWidth={2}
                />
                <span className={hasMinLen ? "text-success font-medium" : "text-text-muted"}>
                  Minimum 8 characters
                </span>
              </div>
            </div>

            {error && (
              <div className="rounded border border-danger/25 bg-danger-bg px-3 py-2.5 text-xs text-danger" role="alert">
                {error}
              </div>
            )}

            <Button type="submit" variant="primary" className="w-full h-10 text-sm" disabled={loading}>
              {loading ? (
                <span className="flex items-center gap-2">
                  <Loader2 className="h-4 w-4 animate-spin" strokeWidth={1.5} />
                  Creating account
                </span>
              ) : role === "teacher" ? (
                "Create professor account"
              ) : (
                "Create student account"
              )}
            </Button>
          </form>

          <p className="border-t border-border pt-5 text-sm text-text-muted">
            Already registered?{" "}
            <Link href="/login" className="text-accent hover:underline font-medium">
              Sign in
            </Link>
          </p>
        </div>
      </main>
    </div>
  );
}
