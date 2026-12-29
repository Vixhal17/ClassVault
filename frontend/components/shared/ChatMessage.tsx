"use client";

import React from "react";
import { ThumbsUp, ThumbsDown, Copy, Check, FileText, Info } from "lucide-react";
import { Button } from "@/components/ui/button";
import { cn } from "@/lib/utils";
import { toast } from "sonner";

export interface SourceCitation {
  fileId: string;
  fileName: string;
  page: number;
  snippet?: string;
}

export interface ChatMessageItem {
  id: string;
  sender: "user" | "assistant";
  content: string;
  sources?: SourceCitation[];
  rating?: "helpful" | "unhelpful" | null;
}

interface ChatMessageProps {
  message: ChatMessageItem;
  onRating?: (messageId: string, rating: "helpful" | "unhelpful") => void;
  onSourceClick?: (source: SourceCitation) => void;
  onSwitchUnit?: () => void;
  isStreaming?: boolean;
}

function isRefusalAnswer(content: string): boolean {
  const lower = content.trim().toLowerCase();
  if (!lower) return false;
  return (
    lower.includes("couldn't find this in the course material") ||
    lower.includes("could not find this in the course material") ||
    lower.includes("not covered in the course material") ||
    lower.includes("not found in the provided course")
  );
}

/**
 * Safe inline formatter: supports **bold**, *italic*, and `code` using React elements only
 * (no dangerouslySetInnerHTML, no clickable untrusted links).
 */
function renderInline(text: string, keyPrefix: string): React.ReactNode[] {
  const tokens = text.split(/(\*\*[^*]+\*\*|`[^`]+`|\*[^*\n]+\*)/g);
  return tokens.map((tok, i) => {
    const k = `${keyPrefix}-${i}`;
    if (tok.startsWith("**") && tok.endsWith("**") && tok.length > 4) {
      return (
        <strong key={k} className="font-semibold text-text">
          {tok.slice(2, -2)}
        </strong>
      );
    }
    if (tok.startsWith("`") && tok.endsWith("`") && tok.length > 2) {
      return (
        <code
          key={k}
          className="rounded-[4px] border border-border bg-panel px-1.5 py-0.5 font-mono text-[13px] text-text"
        >
          {tok.slice(1, -1)}
        </code>
      );
    }
    if (tok.startsWith("*") && tok.endsWith("*") && tok.length > 2) {
      return (
        <em key={k} className="italic">
          {tok.slice(1, -1)}
        </em>
      );
    }
    return <React.Fragment key={k}>{tok}</React.Fragment>;
  });
}

function isTableSeparator(line: string): boolean {
  const stripped = line.trim();
  if (!stripped.includes("|")) return false;
  return /^\|?[\s:|-]+\|?$/.test(stripped) && stripped.includes("-");
}

function splitTableRow(line: string): string[] {
  let s = line.trim();
  if (s.startsWith("|")) s = s.slice(1);
  if (s.endsWith("|")) s = s.slice(0, -1);
  return s.split("|").map((cell) => cell.trim());
}

/**
 * Safe block-level Markdown renderer matching ClassVault's reading-room aesthetic:
 * headings, standalone bold headings, GFM tables, bullet/numbered lists, and paragraphs.
 */
function renderMarkdown(content: string): React.ReactNode[] {
  const lines = content.replace(/\r\n/g, "\n").split("\n");
  const blocks: React.ReactNode[] = [];
  let i = 0;

  while (i < lines.length) {
    const raw = lines[i];
    const trimmed = raw.trim();

    if (!trimmed) {
      i++;
      continue;
    }

    // 1. GFM Table
    if (trimmed.includes("|") && i + 1 < lines.length && isTableSeparator(lines[i + 1])) {
      const headers = splitTableRow(lines[i]);
      i += 2;
      const rows: string[][] = [];
      while (i < lines.length && lines[i].trim().includes("|") && lines[i].trim() !== "") {
        rows.push(splitTableRow(lines[i]));
        i++;
      }
      blocks.push(
        <div key={`tbl-${i}`} className="my-4 w-full overflow-x-auto border-t border-b border-border">
          <table className="w-full border-collapse text-left text-sm">
            <thead>
              <tr className="border-b border-border bg-panel/70">
                {headers.map((h, hi) => (
                  <th
                    key={hi}
                    className="px-3 py-2 text-xs font-semibold text-text align-top first:pl-2 last:pr-2"
                  >
                    {renderInline(h, `th-${i}-${hi}`)}
                  </th>
                ))}
              </tr>
            </thead>
            <tbody className="divide-y divide-border">
              {rows.map((row, ri) => (
                <tr key={ri} className="hover:bg-panel/40 transition-colors">
                  {row.map((cell, ci) => (
                    <td
                      key={ci}
                      className="px-3 py-2.5 text-[13.5px] leading-relaxed text-text align-top first:pl-2 last:pr-2"
                    >
                      {renderInline(cell, `td-${i}-${ri}-${ci}`)}
                    </td>
                  ))}
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      );
      continue;
    }

    // 2. ATX Heading (#, ##, ###)
    const hMatch = trimmed.match(/^(#{1,3})\s+(.+)$/);
    if (hMatch) {
      const level = hMatch[1].length;
      blocks.push(
        <h3
          key={`h-${i}`}
          className={cn(
            "font-serif font-medium text-text mt-5 mb-2 leading-snug",
            level === 1 ? "text-xl" : level === 2 ? "text-lg" : "text-base"
          )}
        >
          {renderInline(hMatch[2], `ht-${i}`)}
        </h3>
      );
      i++;
      continue;
    }

    // 3. Standalone bold section line (**Overall summary**)
    if (/^\*\*[^*]+\*\*$/.test(trimmed)) {
      blocks.push(
        <h4 key={`bh-${i}`} className="font-serif text-base font-medium text-text mt-5 mb-1.5">
          {trimmed.slice(2, -2)}
        </h4>
      );
      i++;
      continue;
    }

    // 4. Unordered bullet list
    if (/^[-*]\s+/.test(trimmed)) {
      const items: string[] = [];
      while (i < lines.length && /^[-*]\s+/.test(lines[i].trim())) {
        items.push(lines[i].trim().replace(/^[-*]\s+/, ""));
        i++;
      }
      blocks.push(
        <ul key={`ul-${i}`} className="my-2.5 list-disc pl-5 space-y-1.5 text-[15px] leading-[1.65] text-text">
          {items.map((item, idx) => (
            <li key={idx}>{renderInline(item, `li-${i}-${idx}`)}</li>
          ))}
        </ul>
      );
      continue;
    }

    // 5. Ordered list
    if (/^\d+\.\s+/.test(trimmed)) {
      const items: string[] = [];
      while (i < lines.length && /^\d+\.\s+/.test(lines[i].trim())) {
        items.push(lines[i].trim().replace(/^\d+\.\s+/, ""));
        i++;
      }
      blocks.push(
        <ol key={`ol-${i}`} className="my-2.5 list-decimal pl-5 space-y-1.5 text-[15px] leading-[1.65] text-text">
          {items.map((item, idx) => (
            <li key={idx}>{renderInline(item, `oli-${i}-${idx}`)}</li>
          ))}
        </ol>
      );
      continue;
    }

    // 6. Paragraph (collect contiguous plain lines)
    const pLines: string[] = [];
    while (
      i < lines.length &&
      lines[i].trim() !== "" &&
      !/^#{1,3}\s+/.test(lines[i].trim()) &&
      !/^[-*]\s+/.test(lines[i].trim()) &&
      !/^\d+\.\s+/.test(lines[i].trim()) &&
      !/^\*\*[^*]+\*\*$/.test(lines[i].trim()) &&
      !(lines[i].trim().includes("|") && i + 1 < lines.length && isTableSeparator(lines[i + 1]))
    ) {
      pLines.push(lines[i].trim());
      i++;
    }
    blocks.push(
      <p key={`p-${i}`} className="my-2 text-[15px] leading-[1.7] text-text">
        {renderInline(pLines.join(" "), `pt-${i}`)}
      </p>
    );
  }

  return blocks;
}

export function ChatMessage({
  message,
  onRating,
  onSourceClick,
  onSwitchUnit,
  isStreaming = false,
}: ChatMessageProps) {
  const [copied, setCopied] = React.useState(false);

  const handleCopy = async () => {
    try {
      await navigator.clipboard.writeText(message.content);
      setCopied(true);
      toast.success("Copied");
      setTimeout(() => setCopied(false), 1800);
    } catch {
      toast.error("Could not copy answer");
    }
  };

  if (message.sender === "user") {
    return (
      <div className="my-5 border-l-2 border-accent pl-4 py-0.5 max-w-[68ch]">
        <p className="text-sm font-medium text-text leading-relaxed">{message.content}</p>
      </div>
    );
  }

  const refusal = !isStreaming && isRefusalAnswer(message.content);

  return (
    <div className="flex flex-col items-start my-5 text-left max-w-full w-full">
      {refusal ? (
        <div className="w-full max-w-[70ch] rounded border border-border bg-panel px-4 py-3 text-sm text-text-muted space-y-2">
          <div className="flex items-start gap-2">
            <Info className="h-4 w-4 shrink-0 mt-0.5 text-text-muted" strokeWidth={1.5} />
            <span className="leading-relaxed text-text">{message.content}</span>
          </div>
          {onSwitchUnit && (
            <div className="pl-6 flex flex-wrap items-center gap-2 text-xs">
              <span>Try widening the scope or reading the uploaded PDFs.</span>
              <button
                type="button"
                onClick={onSwitchUnit}
                className="text-accent hover:underline font-medium"
              >
                Search all units
              </button>
            </div>
          )}
        </div>
      ) : (
        <div className="w-full">{renderMarkdown(message.content)}</div>
      )}

      {message.sources && message.sources.length > 0 && (
        <div className="mt-3.5 flex flex-wrap items-center gap-1.5">
          <span className="text-xs text-text-muted mr-1">Cited from</span>
          {message.sources.map((s, idx) => (
            <button
              key={`${s.fileId}-${s.page}-${idx}`}
              type="button"
              onClick={() => onSourceClick?.(s)}
              title={s.snippet || `Open ${s.fileName} at page ${s.page}`}
              className="inline-flex items-center gap-1.5 rounded-[4px] border border-border bg-panel px-2 py-0.5 text-xs text-accent hover:border-accent hover:bg-bg transition-colors"
            >
              <FileText className="h-3 w-3 shrink-0" strokeWidth={1.5} />
              <span className="truncate max-w-[200px]">{s.fileName}</span>
              <span className="text-text-muted">p. {s.page}</span>
            </button>
          ))}
        </div>
      )}

      {!isStreaming && message.content && (
        <div className="mt-2 flex items-center gap-0.5">
          <Button
            variant="ghost"
            size="icon"
            onClick={handleCopy}
            aria-label="Copy answer"
            title="Copy answer"
            className="h-7 w-7 text-text-muted hover:text-text"
          >
            {copied ? (
              <Check className="h-3.5 w-3.5 text-success" strokeWidth={1.5} />
            ) : (
              <Copy className="h-3.5 w-3.5" strokeWidth={1.5} />
            )}
          </Button>
          {onRating && (
            <>
              <Button
                variant="ghost"
                size="icon"
                onClick={() => onRating(message.id, "helpful")}
                aria-label="Helpful answer"
                title="Helpful"
                className={cn(
                  "h-7 w-7 text-text-muted hover:text-text",
                  message.rating === "helpful" && "text-accent"
                )}
              >
                <ThumbsUp className="h-3.5 w-3.5" strokeWidth={1.5} />
              </Button>
              <Button
                variant="ghost"
                size="icon"
                onClick={() => onRating(message.id, "unhelpful")}
                aria-label="Not helpful answer"
                title="Not helpful"
                className={cn(
                  "h-7 w-7 text-text-muted hover:text-text",
                  message.rating === "unhelpful" && "text-danger"
                )}
              >
                <ThumbsDown className="h-3.5 w-3.5" strokeWidth={1.5} />
              </Button>
            </>
          )}
        </div>
      )}
    </div>
  );
}
