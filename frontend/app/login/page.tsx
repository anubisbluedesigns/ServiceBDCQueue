"use client";

import { useEffect, useRef, useState } from "react";
import { useRouter } from "next/navigation";
import { useAuth } from "@/lib/auth-context";
import toast from "react-hot-toast";

declare global {
  interface Window {
    google?: any;
  }
}

export default function LoginPage() {
  const { agent, login, isLoading } = useAuth();
  const router = useRouter();
  const buttonRef = useRef<HTMLDivElement>(null);
  const [scriptReady, setScriptReady] = useState(false);

  useEffect(() => {
    if (!isLoading && agent) router.replace("/queue");
  }, [agent, isLoading, router]);

  useEffect(() => {
    const script = document.createElement("script");
    script.src = "https://accounts.google.com/gsi/client";
    script.async = true;
    script.onload = () => setScriptReady(true);
    document.head.appendChild(script);
    return () => { document.head.removeChild(script); };
  }, []);

  useEffect(() => {
    if (!scriptReady || !buttonRef.current) return;
    window.google.accounts.id.initialize({
      client_id: process.env.NEXT_PUBLIC_GOOGLE_CLIENT_ID,
      callback: async (response: { credential: string }) => {
        try {
          await login(response.credential);
          router.replace("/queue");
        } catch (err: any) {
          const msg = err?.response?.data?.detail || "Login failed. Make sure your account is registered.";
          toast.error(msg);
        }
      },
    });
    window.google.accounts.id.renderButton(buttonRef.current, {
      theme: "outline",
      size: "large",
      text: "signin_with",
      shape: "rectangular",
      width: 280,
    });
  }, [scriptReady, login, router]);

  if (isLoading) return null;

  return (
    <div className="min-h-screen flex items-center justify-center bg-gray-50">
      <div className="bg-white rounded-2xl shadow-md p-10 flex flex-col items-center gap-6 w-full max-w-sm">
        <div className="text-center">
          <h1 className="text-2xl font-bold text-gray-900">Service BDC Queue</h1>
          <p className="text-sm text-gray-500 mt-1">Twin Falls Subaru &amp; Chevy</p>
        </div>
        <div className="w-px h-8 bg-gray-200" />
        <p className="text-sm text-gray-600 text-center">
          Sign in with your dealership Google account to continue.
        </p>
        <div ref={buttonRef} />
        <p className="text-xs text-gray-400 text-center">
          Only authorized dealership accounts may access this system.
        </p>
      </div>
    </div>
  );
}
