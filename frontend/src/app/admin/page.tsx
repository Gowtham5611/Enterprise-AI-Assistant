"use client";

import * as React from "react";
import { useRouter } from "next/navigation";

export default function AdminIndexRedirect() {
  const router = useRouter();
  React.useEffect(() => {
    router.replace("/admin/users");
  }, [router]);
  return null;
}
