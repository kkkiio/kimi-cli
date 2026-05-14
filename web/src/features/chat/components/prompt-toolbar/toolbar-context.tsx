import { HoverCard, HoverCardContent, HoverCardTrigger } from "@/components/ui/hover-card";
import { Progress } from "@/components/ui/progress";
import type { TokenUsage } from "@/hooks/wireTypes";
import { cn } from "@/lib/utils";
import { ContextProgressIcon } from "@ai-elements";
import { type ReactElement, memo } from "react";

type ToolbarContextIndicatorProps = {
  usagePercent: number;
  usedTokens: number;
  maxTokens: number;
  tokenUsage: TokenUsage | null;
  contextBreakdown?: Record<string, number> | null;
  className?: string;
};

/**
 * Context Breakdown UI
 *
 * Displays the distribution of tokens across different logical categories (System, Tools, Rules, Skills, Conversation).
 * The backend calculates these proportions by estimating character lengths of each category and proportionally
 * allocating the precise token count returned by the API, ensuring the sum matches the exact token count.
 */
export const ToolbarContextIndicator = memo(function ToolbarContextIndicatorComponent({
  usagePercent,
  usedTokens,
  maxTokens,
  tokenUsage,
  contextBreakdown,
  className,
}: ToolbarContextIndicatorProps): ReactElement {
  const usedPercent = maxTokens > 0 ? usedTokens / maxTokens : 0;

  const used = new Intl.NumberFormat("en-US", {
    notation: "compact",
  }).format(usedTokens);
  const total = new Intl.NumberFormat("en-US", {
    notation: "compact",
  }).format(maxTokens);
  const visibleBreakdown =
    contextBreakdown && Object.values(contextBreakdown).some((ratio) => ratio > 0)
      ? contextBreakdown
      : null;

  return (
    <HoverCard openDelay={200} closeDelay={150}>
      <HoverCardTrigger asChild>
        <button
          type="button"
          className={cn(
            "flex items-center gap-1.5 h-7 px-2.5 rounded-full text-xs font-medium",
            "transition-colors cursor-default border",
            "bg-transparent text-muted-foreground border-border/60",
            "hover:text-foreground hover:border-border",
            className,
          )}
        >
          <ContextProgressIcon usedPercent={usedPercent} size={14} />
          <span>{usagePercent.toFixed(1)}% context</span>
        </button>
      </HoverCardTrigger>
      <HoverCardContent align="end" side="top" sideOffset={8} className="w-64 p-0">
        <div className="w-full space-y-2 p-3">
          <div className="flex items-center justify-between gap-3 text-xs">
            <p>{usagePercent.toFixed(1)}%</p>
            <p className="font-mono text-muted-foreground">
              {used} / {total}
            </p>
          </div>
          {visibleBreakdown ? (
            <SegmentedProgressBar breakdown={visibleBreakdown} usagePercent={usagePercent} />
          ) : (
            <Progress className="bg-muted" value={usagePercent} />
          )}
        </div>

        {visibleBreakdown && (
          <div className="border-t p-3 space-y-2.5 text-xs">
            <div className="space-y-1">
              <div className="text-[11px] font-medium text-muted-foreground">Context Breakdown</div>
              <BreakdownLegend breakdown={visibleBreakdown} usedTokens={usedTokens} />
            </div>
          </div>
        )}

        {tokenUsage && (
          <div className="border-t p-3 space-y-2.5 text-xs">
            <ApiUsage tokenUsage={tokenUsage} />
          </div>
        )}
      </HoverCardContent>
    </HoverCard>
  );
});

// ─── Color config ───
const BREAKDOWN_COLORS: Record<string, string> = {
  system: "hsl(0 0% 55%)",
  tools: "hsl(270 60% 55%)",
  rules: "hsl(145 55% 45%)",
  skills: "hsl(38 80% 55%)",
  conversation: "hsl(20 85% 55%)",
};

const BREAKDOWN_LABELS: Record<string, string> = {
  system: "System",
  tools: "Tools",
  rules: "Rules",
  skills: "Skills",
  conversation: "Conversation",
};

// ─── SegmentedProgressBar ───
function SegmentedProgressBar({
  breakdown,
  usagePercent,
}: {
  breakdown: Record<string, number>;
  usagePercent: number;
}) {
  const positions: Record<string, number> = {
    system: 0,
    tools: 1,
    rules: 2,
    skills: 3,
    conversation: 4,
  };

  const entries = Object.entries(breakdown).sort(
    ([a], [b]) => (positions[a] ?? positions.length) - (positions[b] ?? positions.length),
  );
  return (
    <div className="h-1.5 w-full bg-muted rounded-full overflow-hidden flex">
      {entries.map(([key, ratio]) => (
        <div
          key={key}
          style={{
            width: `${ratio * usagePercent}%`,
            backgroundColor: BREAKDOWN_COLORS[key],
          }}
        />
      ))}
    </div>
  );
}

// ─── BreakdownLegend ───
function BreakdownLegend({ breakdown, usedTokens }: { breakdown: Record<string, number>; usedTokens: number }) {
  const fmt = new Intl.NumberFormat("en-US", { notation: "compact" });
  const entries = Object.entries(breakdown).filter(([, v]) => v > 0);

  return (
    <div className="space-y-1">
      {entries.map(([key, ratio]) => (
        <div key={key} className="flex items-center justify-between text-xs">
          <div className="flex items-center gap-2">
            <span className="w-2.5 h-2.5 rounded-sm shrink-0" style={{ backgroundColor: BREAKDOWN_COLORS[key] }} />
            <span className="text-muted-foreground">{BREAKDOWN_LABELS[key] ?? key}</span>
          </div>
          <span className="tabular-nums">{fmt.format(Math.round(ratio * usedTokens))}</span>
        </div>
      ))}
    </div>
  );
}

// ─── API Usage ───
function ApiUsage({ tokenUsage }: { tokenUsage: TokenUsage }) {
  const totalInput = tokenUsage.input_other + tokenUsage.input_cache_read + tokenUsage.input_cache_creation;
  const cachePercent = totalInput > 0 ? Math.round((tokenUsage.input_cache_read / totalInput) * 10000) / 100 : 0;
  const fmt = new Intl.NumberFormat("en-US", { notation: "compact" });

  return (
    <div className="space-y-1.5">
      <div className="text-[11px] font-medium text-muted-foreground">Latest API Usage</div>
      <div className="space-y-1">
        <div className="flex items-center justify-between text-muted-foreground">
          <span>Input Tokens</span>
          <span className="tabular-nums">
            {fmt.format(totalInput)}
            <span className="text-emerald-600 dark:text-emerald-500 ml-1">({cachePercent}% cached)</span>
          </span>
        </div>
        {tokenUsage.input_cache_creation > 0 && (
          <div className="flex items-center justify-between text-muted-foreground">
            <span>Cache Written</span>
            <span className="tabular-nums">{fmt.format(tokenUsage.input_cache_creation)}</span>
          </div>
        )}
        <div className="flex items-center justify-between text-muted-foreground">
          <span>Output Tokens</span>
          <span className="tabular-nums font-medium text-foreground">{fmt.format(tokenUsage.output)}</span>
        </div>
      </div>
    </div>
  );
}
