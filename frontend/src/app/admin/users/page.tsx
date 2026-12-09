"use client";

import * as React from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { toast } from "sonner";
import { AppShell } from "@/components/app-shell";
import { AuthGuard } from "@/components/auth-guard";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Input } from "@/components/ui/input";
import { ApiClientError, apiFetch } from "@/lib/api";
import type { User, UserRole } from "@/types/api";

export default function AdminUsersPage() {
  const queryClient = useQueryClient();
  const [newName, setNewName] = React.useState("");
  const [newEmail, setNewEmail] = React.useState("");
  const [newDept, setNewDept] = React.useState("Engineering");
  const [newRole, setNewRole] = React.useState<UserRole>("employee");
  const [newPassword, setNewPassword] = React.useState("");

  const usersQuery = useQuery({
    queryKey: ["admin-users"],
    queryFn: () => apiFetch<User[]>("/admin/users"),
  });

  const createMutation = useMutation({
    mutationFn: (payload: {
      name: string;
      email: string;
      department: string;
      role: UserRole;
      password: string;
    }) =>
      apiFetch<User>("/admin/users", {
        method: "POST",
        body: JSON.stringify(payload),
      }),
    onSuccess: () => {
      toast.success("User created");
      setNewName("");
      setNewEmail("");
      setNewPassword("");
      queryClient.invalidateQueries({ queryKey: ["admin-users"] });
    },
    onError: (err) => {
      toast.error(err instanceof ApiClientError ? err.message : "Failed to create user");
    },
  });

  const updateMutation = useMutation({
    mutationFn: ({
      id,
      payload,
    }: {
      id: string;
      payload: { role?: UserRole; is_active?: boolean };
    }) =>
      apiFetch<User>(`/admin/users/${id}`, {
        method: "PATCH",
        body: JSON.stringify(payload),
      }),
    onSuccess: () => {
      toast.success("User updated");
      queryClient.invalidateQueries({ queryKey: ["admin-users"] });
    },
    onError: (err) => {
      toast.error(err instanceof ApiClientError ? err.message : "Failed");
    },
  });

  return (
    <AuthGuard allowedRoles={["admin"]}>
      <AppShell>
        <div className="space-y-6">
          <div>
            <h1 className="text-2xl font-bold tracking-tight">User Management</h1>
            <p className="text-sm text-muted-foreground">
              Assign roles and manage employee access
            </p>
          </div>

          <Card>
            <CardHeader>
              <CardTitle className="text-base">Create User Account</CardTitle>
            </CardHeader>
            <CardContent>
              <form
                onSubmit={(e) => {
                  e.preventDefault();
                  createMutation.mutate({
                    name: newName,
                    email: newEmail,
                    department: newDept,
                    role: newRole,
                    password: newPassword,
                  });
                }}
                className="grid gap-3 sm:grid-cols-5"
              >
                <Input
                  placeholder="Full Name"
                  value={newName}
                  onChange={(e) => setNewName(e.target.value)}
                  required
                />
                <Input
                  type="email"
                  placeholder="Work Email"
                  value={newEmail}
                  onChange={(e) => setNewEmail(e.target.value)}
                  required
                />
                <Input
                  placeholder="Department"
                  value={newDept}
                  onChange={(e) => setNewDept(e.target.value)}
                  required
                />
                <select
                  className="h-10 rounded-md border border-input bg-background px-3 text-sm"
                  value={newRole}
                  onChange={(e) => setNewRole(e.target.value as UserRole)}
                >
                  <option value="employee">employee</option>
                  <option value="manager">manager</option>
                  <option value="viewer">viewer</option>
                  <option value="admin">admin</option>
                </select>
                <div className="flex gap-2">
                  <Input
                    type="password"
                    minLength={8}
                    placeholder="Password (8+ chars)"
                    value={newPassword}
                    onChange={(e) => setNewPassword(e.target.value)}
                    required
                  />
                  <Button type="submit" disabled={createMutation.isPending}>
                    Add
                  </Button>
                </div>
              </form>
            </CardContent>
          </Card>

          <Card>
            <CardHeader>
              <CardTitle className="text-base">Directory</CardTitle>
            </CardHeader>
            <CardContent>
              <div className="overflow-x-auto">
                <table className="w-full text-left text-sm">
                  <thead className="border-b text-xs uppercase text-muted-foreground">
                    <tr>
                      <th className="py-2 pr-4">Name</th>
                      <th className="py-2 pr-4">Email</th>
                      <th className="py-2 pr-4">Department</th>
                      <th className="py-2 pr-4">Role</th>
                      <th className="py-2 pr-4">Status</th>
                      <th className="py-2 text-right">Action</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y">
                    {(usersQuery.data ?? []).map((u) => (
                      <tr key={u.id}>
                        <td className="py-3 pr-4 font-medium">{u.name}</td>
                        <td className="py-3 pr-4 text-muted-foreground">{u.email}</td>
                        <td className="py-3 pr-4">{u.department}</td>
                        <td className="py-3 pr-4">
                          <select
                            className="h-8 rounded border border-input bg-background px-2 text-xs"
                            value={u.role}
                            onChange={(e) =>
                              updateMutation.mutate({
                                id: u.id,
                                payload: { role: e.target.value as UserRole },
                              })
                            }
                          >
                            <option value="employee">employee</option>
                            <option value="manager">manager</option>
                            <option value="viewer">viewer</option>
                            <option value="admin">admin</option>
                          </select>
                        </td>
                        <td className="py-3 pr-4">
                          <Badge variant={u.is_active ? "success" : "destructive"}>
                            {u.is_active ? "Active" : "Inactive"}
                          </Badge>
                        </td>
                        <td className="py-3 text-right">
                          <Button
                            size="sm"
                            variant="outline"
                            onClick={() =>
                              updateMutation.mutate({
                                id: u.id,
                                payload: { is_active: !u.is_active },
                              })
                            }
                          >
                            {u.is_active ? "Deactivate" : "Activate"}
                          </Button>
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            </CardContent>
          </Card>
        </div>
      </AppShell>
    </AuthGuard>
  );
}
