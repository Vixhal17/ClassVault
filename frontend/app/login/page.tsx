"use client";

import * as React from "react";
import Link from "next/link";
import { useAuth } from "@/lib/auth";
import { Button } from "@/components/ui/button";
import { FormField } from "@/components/shared/FormField";
import { Loader2, Eye, EyeOff } from "lucide-react";

export default function LoginPage() {
  const { login } = useAuth();
  const [email, setEmail] = React.useState("");
  const [password, setPassword] = React.useState("");
  const [showPassword, setShowPassword] = React.useState(false);
  const [error, setError] = React.useState("");
  const [loading, setLoading] = React.useState(false);

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    setError("");

    if (!email) {
      setError("Enter your email address.");
      return;
    }
    if (!password) {
      setError("Enter your password.");
      return;
    }

    setLoading(true);
    try {
      await login(email, password);
    } catch (err: unknown) {
      if (err instanceof Error) {
        setError(err.message);
      } else {
        setError("Email or password is incorrect.");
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
            Every answer anchored to the page it came from.
          </h2>
          <p className="text-sm text-white/80 leading-relaxed max-w-sm">
            A calm reading room for university courses. Instructors file lecture PDFs by unit; students read the source directly and ask questions restricted to their enrolled material.
          </p>

          <dl className="divide-y divide-white/20 border-t border-b border-white/20 text-sm">
            <div className="flex justify-between py-3 gap-4">
              <dt className="font-medium text-white">Page citations</dt>
              <dd className="text-white/75 text-right">Opens right beside chat</dd>
            </div>
            <div className="flex justify-between py-3 gap-4">
              <dt className="font-medium text-white">Course isolation</dt>
              <dd className="text-white/75 text-right">Enforced per enrollment</dd>
            </div>
            <div className="flex justify-between py-3 gap-4">
              <dt className="font-medium text-white">Injection defense</dt>
              <dd className="text-white/75 text-right">Untrusted PDF boundaries</dd>
            </div>
          </dl>
        </div>

        <p className="text-xs text-white/60">University course library</p>
      </aside>

      {/* Reading-Room Sign-In Column */}
      <main className="lg:col-span-7 flex items-center justify-center px-6 py-12 sm:px-12">
        <div className="w-full max-w-[380px] space-y-8">
          <div className="lg:hidden flex items-center gap-2.5 border-b border-border pb-4">
            <span className="h-5 w-0.5 bg-accent" aria-hidden="true" />
            <span className="font-serif text-xl font-medium tracking-tight text-text">ClassVault</span>
          </div>

          <header className="space-y-2">
            <h1 className="font-serif text-3xl font-medium tracking-tight text-text">
              Sign in
            </h1>
            <p className="text-sm text-text-muted">
              Enter your university email and password to open your courses.
            </p>
          </header>

          <form onSubmit={handleSubmit} className="space-y-5">
            <FormField
              label="Email address"
              type="email"
              value={email}
              onChange={(e) => setEmail(e.target.value)}
              disabled={loading}
              autoComplete="email"
              placeholder="name@university.edu"
              required
            />

            <div className="relative">
              <FormField
                label="Password"
                type={showPassword ? "text" : "password"}
                value={password}
                onChange={(e) => setPassword(e.target.value)}
                disabled={loading}
                autoComplete="current-password"
                placeholder="Your password"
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

            {error && (
              <div className="rounded border border-danger/25 bg-danger-bg px-3 py-2.5 text-xs text-danger" role="alert">
                {error}
              </div>
            )}

            <Button
              type="submit"
              variant="primary"
              className="w-full gap-2 h-10 text-sm"
              disabled={loading}
            >
              {loading && <Loader2 className="h-4 w-4 animate-spin" strokeWidth={1.5} />}
              {loading ? "Signing in" : "Sign in"}
            </Button>
          </form>

          <p className="border-t border-border pt-6 text-sm text-text-muted">
            Need an account?{" "}
            <Link href="/register" className="text-accent hover:underline font-medium">
              Create one
            </Link>
          </p>
        </div>
      </main>
    </div>
  );
}
