"use client";

import dynamic from "next/dynamic";
import { Skeleton } from "@/components/ui/skeleton";

const InnerBarChart = dynamic(() => import("@/components/charts/bar-chart-impl"), {
  ssr: false,
  loading: () => <Skeleton className="h-64 w-full rounded-lg" />,
});

export interface BarSeries {
  dataKey: string;
  name?: string;
  color: string;
}

export function LazyBarChart({
  data,
  xKey,
  series,
  showLegend = false,
  yDomain,
}: {
  data: Array<Record<string, string | number>>;
  xKey: string;
  series: BarSeries[];
  showLegend?: boolean;
  yDomain?: [number, number];
}) {
  return <InnerBarChart data={data} xKey={xKey} series={series} showLegend={showLegend} yDomain={yDomain} />;
}
