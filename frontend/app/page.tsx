"use client";

import { useEffect } from "react";
import { useRouter } from "next/navigation";
import { useAuth } from "@/lib/auth-context";

export default function Home() {
  const { agent, isLoading } = useAuth();
  const router = useRouter();

  useEffect(() => {
    if (isLoading) return;
    if (agent) router.replace("/queue");
    else router.replace("/login");
  }, [agent, isLoading, router]);

  return null;
}
