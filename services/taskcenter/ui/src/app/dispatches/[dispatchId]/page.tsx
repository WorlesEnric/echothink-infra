"use client";

import Link from "next/link";
import { ArrowLeft } from "lucide-react";

import { DispatchDetailPanel } from "@/components/dispatches/dispatch-detail-panel";
import { Button } from "@/components/ui/button";

type DispatchDetailPageProps = {
  params: {
    dispatchId: string;
  };
};

export default function DispatchDetailPage({ params }: DispatchDetailPageProps) {
  return (
    <div className="space-y-6">
      <Button asChild variant="ghost" className="w-fit px-0 hover:bg-transparent">
        <Link href="/dispatches">
          <ArrowLeft className="mr-2 h-4 w-4" />
          Back to Dispatches
        </Link>
      </Button>

      <DispatchDetailPanel dispatchId={params.dispatchId} />
    </div>
  );
}
