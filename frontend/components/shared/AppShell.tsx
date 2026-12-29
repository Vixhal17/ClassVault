"use client";

import * as React from "react";
import Link from "next/link";
import { usePathname } from "next/navigation";
import { Menu, LogOut, X, BookOpen, Shield, LayoutGrid } from "lucide-react";
import { Button } from "@/components/ui/button";
import { cn } from "@/lib/utils";

export interface CourseNav {
  id: string;
  name: string;
  code: string;
}

interface AppShellProps {
  userEmail?: string;
  userRole?: string;
  courses?: CourseNav[];
  currentCourseTitle?: string;
  onSignOut?: () => void;
  children: React.ReactNode;
}

export function AppShell({
  userEmail = "student@classvault.local",
  userRole = "student",
  courses = [],
  currentCourseTitle,
  onSignOut,
  children,
}: AppShellProps) {
  const pathname = usePathname();
  const [mobileMenuOpen, setMobileMenuOpen] = React.useState(false);

  const navContent = (
    <div className="flex h-full flex-col justify-between px-4 py-6">
      <div className="space-y-6">
        {/* Primary Nav */}
        <nav aria-label="Primary" className="space-y-0.5">
          <Link
            href="/courses"
            onClick={() => setMobileMenuOpen(false)}
            className={cn(
              "flex items-center gap-2.5 rounded px-2.5 py-2 text-sm transition-colors",
              pathname === "/courses"
                ? "bg-bg font-medium text-accent border border-border"
                : "text-text-muted hover:text-text hover:bg-bg/60 border border-transparent"
            )}
          >
            <LayoutGrid className="h-4 w-4 shrink-0" strokeWidth={1.5} />
            <span>Courses</span>
          </Link>

          {userRole === "admin" && (
            <Link
              href="/admin/audit"
              onClick={() => setMobileMenuOpen(false)}
              className={cn(
                "flex items-center gap-2.5 rounded px-2.5 py-2 text-sm transition-colors",
                pathname === "/admin/audit"
                  ? "bg-bg font-medium text-accent border border-border"
                  : "text-text-muted hover:text-text hover:bg-bg/60 border border-transparent"
              )}
            >
              <Shield className="h-4 w-4 shrink-0" strokeWidth={1.5} />
              <span>Admin console</span>
            </Link>
          )}
        </nav>

        {/* Course Index */}
        {courses.length > 0 && (
          <div className="space-y-1 border-t border-border pt-5">
            <div className="px-2.5 pb-1.5 text-xs font-medium text-text-muted">
              Your courses
            </div>
            <div className="space-y-0.5">
              {courses.map((course) => {
                const active = pathname?.includes(`/courses/${course.id}`);
                return (
                  <Link
                    key={course.id}
                    href={`/courses/${course.id}`}
                    onClick={() => setMobileMenuOpen(false)}
                    className={cn(
                      "flex items-center gap-2.5 rounded px-2.5 py-1.5 text-sm transition-colors",
                      active
                        ? "bg-bg font-medium text-accent border border-border"
                        : "text-text-muted hover:text-text hover:bg-bg/60 border border-transparent"
                    )}
                  >
                    <BookOpen className="h-3.5 w-3.5 shrink-0" strokeWidth={1.5} />
                    <span className="truncate">{course.name}</span>
                  </Link>
                );
              })}
            </div>
          </div>
        )}
      </div>

      {/* Account Footer (mobile drawer & desktop bottom) */}
      <div className="border-t border-border pt-4 space-y-2">
        <div className="px-2.5 space-y-0.5">
          <div className="truncate text-xs font-medium text-text" title={userEmail}>
            {userEmail}
          </div>
          <div className="text-xs text-text-muted capitalize">{userRole}</div>
        </div>
        <Button
          variant="ghost"
          size="sm"
          onClick={onSignOut}
          className="w-full justify-start gap-2 text-xs text-text-muted hover:text-danger px-2.5"
        >
          <LogOut className="h-3.5 w-3.5" strokeWidth={1.5} />
          Sign out
        </Button>
      </div>
    </div>
  );

  return (
    <div className="min-h-screen flex flex-col bg-bg">
      {/* Top Academic Bar */}
      <header className="sticky top-0 z-40 flex h-14 items-center justify-between border-b border-border bg-bg px-4 md:px-6">
        <div className="flex items-center gap-3 min-w-0">
          <Button
            variant="ghost"
            size="icon"
            onClick={() => setMobileMenuOpen(!mobileMenuOpen)}
            aria-label="Toggle navigation menu"
            className="md:hidden h-8 w-8"
          >
            {mobileMenuOpen ? (
              <X className="h-4 w-4" strokeWidth={1.5} />
            ) : (
              <Menu className="h-4 w-4" strokeWidth={1.5} />
            )}
          </Button>
          <Link href="/courses" className="flex items-center gap-2.5 shrink-0">
            <span className="h-4 w-0.5 bg-accent" aria-hidden="true" />
            <span className="font-serif text-lg font-medium tracking-tight text-text">
              ClassVault
            </span>
          </Link>
          {currentCourseTitle && (
            <>
              <span className="hidden sm:inline text-border">/</span>
              <span className="hidden sm:inline text-sm text-text-muted truncate max-w-[360px]">
                {currentCourseTitle}
              </span>
            </>
          )}
        </div>

        <div className="flex items-center gap-3">
          <span className="hidden sm:inline text-xs text-text-muted capitalize">
            {userRole}
          </span>
          <Button
            variant="ghost"
            size="sm"
            onClick={onSignOut}
            className="hidden sm:inline-flex gap-1.5 text-xs text-text-muted hover:text-danger"
          >
            <LogOut className="h-3.5 w-3.5" strokeWidth={1.5} />
            Sign out
          </Button>
        </div>
      </header>

      <div className="flex flex-1 min-h-0">
        {/* Desktop Index Rail */}
        <aside className="hidden md:flex w-[224px] shrink-0 flex-col border-r border-border bg-panel">
          {navContent}
        </aside>

        {/* Mobile Drawer Overlay */}
        {mobileMenuOpen && (
          <div className="md:hidden fixed inset-0 z-50 flex">
            <div
              className="fixed inset-0 bg-black/40"
              onClick={() => setMobileMenuOpen(false)}
            />
            <div className="relative z-50 w-[260px] bg-panel border-r border-border shadow-dialog">
              {navContent}
            </div>
          </div>
        )}

        {/* Main Reading Area */}
        <main className="flex-1 w-full max-w-[1040px] mx-auto px-5 py-8 sm:px-8 sm:py-10 text-left">
          {children}
        </main>
      </div>
    </div>
  );
}
