"use client";

import React from "react";
import * as DialogPrimitive from "@radix-ui/react-dialog";
import { X, ExternalLink, Loader2 } from "lucide-react";
import { Button } from "@/components/ui/button";

interface PdfPreviewDrawerProps {
  open: boolean;
  onOpenChange: (open: boolean) => void;
  fileName: string;
  page: number;
  url: string | null;
  snippet?: string;
  loading?: boolean;
}

export function PdfPreviewDrawer({
  open,
  onOpenChange,
  fileName,
  page,
  url,
  snippet,
  loading = false,
}: PdfPreviewDrawerProps) {
  const viewerUrl = url ? `${url}${url.includes("#") ? "" : `#page=${page}`}` : null;

  return (
    <DialogPrimitive.Root open={open} onOpenChange={onOpenChange}>
      <DialogPrimitive.Portal>
        <DialogPrimitive.Overlay className="fixed inset-0 z-50 bg-black/40 transition-opacity" />
        <DialogPrimitive.Content className="fixed right-0 top-0 z-50 flex h-full w-full max-w-2xl flex-col border-l border-border bg-bg shadow-dialog focus:outline-none">
          <div className="flex items-center justify-between border-b border-border px-5 py-3.5 gap-3">
            <div className="min-w-0">
              <DialogPrimitive.Title className="font-serif text-lg font-medium text-text truncate">
                {fileName}
              </DialogPrimitive.Title>
              <DialogPrimitive.Description className="text-xs text-text-muted">
                Page {page}
              </DialogPrimitive.Description>
            </div>
            <div className="flex items-center gap-1.5 shrink-0">
              {viewerUrl && (
                <Button
                  variant="secondary"
                  size="sm"
                  onClick={() => window.open(viewerUrl, "_blank")}
                  className="gap-1.5 text-xs"
                >
                  <ExternalLink className="h-3.5 w-3.5" strokeWidth={1.5} />
                  Open in tab
                </Button>
              )}
              <Button
                variant="ghost"
                size="icon"
                onClick={() => onOpenChange(false)}
                aria-label="Close PDF preview"
                className="h-8 w-8 text-text-muted hover:text-text"
              >
                <X className="h-4 w-4" strokeWidth={1.5} />
              </Button>
            </div>
          </div>

          {snippet && (
            <div className="border-b border-border bg-panel px-5 py-3">
              <span className="text-xs font-medium text-text-muted block mb-1">
                Cited excerpt
              </span>
              <p className="text-xs text-text leading-relaxed max-h-24 overflow-y-auto">
                {snippet}
              </p>
            </div>
          )}

          <div className="flex-1 bg-panel overflow-hidden">
            {loading ? (
              <div className="flex h-full items-center justify-center gap-2 text-sm text-text-muted">
                <Loader2 className="h-4 w-4 animate-spin" strokeWidth={1.5} />
                Loading preview
              </div>
            ) : viewerUrl ? (
              <iframe
                title={`${fileName} page ${page}`}
                src={viewerUrl}
                className="h-full w-full border-0"
              />
            ) : (
              <div className="flex h-full items-center justify-center text-sm text-text-muted px-6 text-center">
                Preview unavailable for this document.
              </div>
            )}
          </div>
        </DialogPrimitive.Content>
      </DialogPrimitive.Portal>
    </DialogPrimitive.Root>
  );
}
