"use client";

import * as React from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Search, UserPlus } from "lucide-react";
import { toast } from "sonner";
import { AppShell } from "@/components/app-shell";
import { AuthGuard } from "@/components/auth-guard";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Dialog } from "@/components/ui/dialog";
import { EmptyState } from "@/components/ui/empty-state";
import { Input } from "@/components/ui/input";
import { PageHeader } from "@/components/ui/page-header";
import { Select } from "@/components/ui/select";
import { TableSkeleton } from "@/components/ui/skeleton";
import { StatusChip } from "@/components/ui/status-chip";
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table";
import { ApiClientError, apiFetch } from "@/lib/api";
import type { User, UserRole } from "@/types/api";

export default function AdminUsersPage() {
  const queryClient = useQueryClient();
  const [search, setSearch] = React.useState("");
  const [createOpen, setCreateOpen] = React.useState(false);
  const [confirmUser, setConfirmUser] = React.useState<User | null>(null);
  const [newName, setNewName] = React.useState("");
  const [newEmail, setNewEmail] = React.useState("");
  const [newDept, setNewDept] = React.useState("");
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
      setCreateOpen(false);
      setNewName("");
      setNewEmail("");
      setNewDept("");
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
      setConfirmUser(null);
      queryClient.invalidateQueries({ queryKey: ["admin-users"] });
    },
    onError: (err) => {
      toast.error(err instanceof ApiClientError ? err.message : "Failed");
    },
  });

  const filteredUsers = React.useMemo(() => {
    const q = search.trim().toLowerCase();
    const list = usersQuery.data ?? [];
    if (!q) return list;
    return list.filter(
      (u) =>
        u.name.toLowerCase().includes(q) ||
        u.email.toLowerCase().includes(q) ||
        u.department.toLowerCase().includes(q)
    );
  }, [usersQuery.data, search]);

  return (
    <AuthGuard allowedRoles={["admin"]}>
      <AppShell>
        <div className="space-y-6">
          <PageHeader
            breadcrumbs={[{ label: "Administration" }, { label: "Users" }]}
            title="User Management"
            description="Provision employee accounts, assign roles, and audit active access."
            actions={
              <Button type="button" size="sm" onClick={() => setCreateOpen(true)}>
                <UserPlus className="h-4 w-4" aria-hidden="true" />
                Create User
              </Button>
            }
          />

          <Card>
            <CardHeader className="flex flex-wrap flex-row items-center justify-between gap-3">
              <div>
                <CardTitle>Directory</CardTitle>
                <CardDescription>
                  {(usersQuery.data ?? []).length} provisioned account(s)
                </CardDescription>
              </div>
              <div className="relative w-full sm:w-64">
                <Search
                  className="pointer-events-none absolute left-3 top-1/2 h-4 w-4 -translate-y-1/2 text-muted-foreground"
                  aria-hidden="true"
                />
                <Input
                  aria-label="Search users"
                  placeholder="Filter name, email, dept..."
                  className="h-9 pl-9 text-xs"
                  value={search}
                  onChange={(e) => setSearch(e.target.value)}
                />
              </div>
            </CardHeader>
            <CardContent>
              {usersQuery.isLoading ? (
                <TableSkeleton rows={4} cols={6} />
              ) : filteredUsers.length === 0 ? (
                <EmptyState
                  icon={UserPlus}
                  title="No matching users"
                  description="Adjust your search filter or create a new user account."
                />
              ) : (
                <Table>
                  <TableHeader>
                    <TableRow>
                      <TableHead>Name</TableHead>
                      <TableHead>Email</TableHead>
                      <TableHead>Department</TableHead>
                      <TableHead>Role</TableHead>
                      <TableHead>Status</TableHead>
                      <TableHead className="text-right">Action</TableHead>
                    </TableRow>
                  </TableHeader>
                  <TableBody>
                    {filteredUsers.map((u) => (
                      <TableRow key={u.id}>
                        <TableCell className="font-medium">{u.name}</TableCell>
                        <TableCell className="text-muted-foreground">{u.email}</TableCell>
                        <TableCell>{u.department}</TableCell>
                        <TableCell className="min-w-[130px]">
                          <Select
                            aria-label={`Role for ${u.email}`}
                            className="h-8 text-xs"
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
                          </Select>
                        </TableCell>
                        <TableCell>
                          <StatusChip status={u.is_active ? "active" : "inactive"} label={u.is_active ? "Active" : "Inactive"} />
                        </TableCell>
                        <TableCell className="text-right">
                          <Button
                            type="button"
                            size="sm"
                            variant="outline"
                            onClick={() => setConfirmUser(u)}
                          >
                            {u.is_active ? "Deactivate" : "Activate"}
                          </Button>
                        </TableCell>
                      </TableRow>
                    ))}
                  </TableBody>
                </Table>
              )}
            </CardContent>
          </Card>
        </div>

        {/* Create User Dialog */}
        <Dialog
          open={createOpen}
          onClose={() => setCreateOpen(false)}
          title="Create User Account"
          description="Provision an invitation-only account with an initial role."
        >
          <form
            onSubmit={(e) => {
              e.preventDefault();
              createMutation.mutate({
                name: newName,
                email: newEmail,
                department: newDept || "General",
                role: newRole,
                password: newPassword,
              });
            }}
            className="space-y-4"
          >
            <Input
              id="create-user-name"
              label="Full Name"
              placeholder="Enter full name"
              value={newName}
              onChange={(e) => setNewName(e.target.value)}
              required
            />
            <Input
              id="create-user-email"
              label="Work Email"
              type="email"
              autoComplete="off"
              placeholder="Enter work email"
              value={newEmail}
              onChange={(e) => setNewEmail(e.target.value)}
              required
            />
            <div className="grid gap-3 sm:grid-cols-2">
              <Input
                id="create-user-dept"
                label="Department"
                placeholder="Engineering"
                value={newDept}
                onChange={(e) => setNewDept(e.target.value)}
                required
              />
              <Select
                id="create-user-role"
                label="Role"
                value={newRole}
                onChange={(e) => setNewRole(e.target.value as UserRole)}
              >
                <option value="employee">employee</option>
                <option value="manager">manager</option>
                <option value="viewer">viewer</option>
                <option value="admin">admin</option>
              </Select>
            </div>
            <Input
              id="create-user-password"
              label="Initial Password"
              type="password"
              autoComplete="new-password"
              minLength={8}
              placeholder="Minimum 8 characters"
              value={newPassword}
              onChange={(e) => setNewPassword(e.target.value)}
              required
            />
            <div className="flex justify-end gap-2 pt-2">
              <Button type="button" variant="outline" onClick={() => setCreateOpen(false)}>
                Cancel
              </Button>
              <Button type="submit" loading={createMutation.isPending}>
                Create User
              </Button>
            </div>
          </form>
        </Dialog>

        {/* Deactivate/Activate Confirmation Dialog */}
        <Dialog
          open={Boolean(confirmUser)}
          onClose={() => setConfirmUser(null)}
          title={confirmUser?.is_active ? "Deactivate User" : "Activate User"}
        >
          {confirmUser && (
            <div className="space-y-4">
              <p className="text-sm text-foreground">
                {confirmUser.is_active
                  ? `Revoke active workspace access for ${confirmUser.name} (${confirmUser.email})?`
                  : `Restore workspace access for ${confirmUser.name} (${confirmUser.email})?`}
              </p>
              <div className="flex justify-end gap-2">
                <Button type="button" variant="outline" onClick={() => setConfirmUser(null)}>
                  Cancel
                </Button>
                <Button
                  type="button"
                  variant={confirmUser.is_active ? "destructive" : "default"}
                  loading={updateMutation.isPending}
                  onClick={() =>
                    updateMutation.mutate({
                      id: confirmUser.id,
                      payload: { is_active: !confirmUser.is_active },
                    })
                  }
                >
                  Confirm
                </Button>
              </div>
            </div>
          )}
        </Dialog>
      </AppShell>
    </AuthGuard>
  );
}
