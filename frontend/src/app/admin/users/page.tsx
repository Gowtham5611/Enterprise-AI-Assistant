"use client";

import * as React from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Check, CheckCircle2, Search, Sliders, UserPlus, XCircle } from "lucide-react";
import { toast } from "sonner";
import { AppShell } from "@/components/app-shell";
import { AuthGuard } from "@/components/auth-guard";
import { Badge } from "@/components/ui/badge";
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
import { adminUsersApi, ApiClientError, apiFetch } from "@/lib/api";
import type { User, UserRole } from "@/types/api";

export default function AdminUsersPage() {
  const queryClient = useQueryClient();
  const [search, setSearch] = React.useState("");
  const [createOpen, setCreateOpen] = React.useState(false);
  const [confirmUser, setConfirmUser] = React.useState<User | null>(null);
  const [approveTarget, setApproveTarget] = React.useState<User | null>(null);
  const [approveRole, setApproveRole] = React.useState<UserRole>("employee");
  const [approveDept, setApproveDept] = React.useState("");
  const [quotaTarget, setQuotaTarget] = React.useState<User | null>(null);
  const [selectedPendingIds, setSelectedPendingIds] = React.useState<string[]>([]);

  const [qDocs, setQDocs] = React.useState("10");
  const [qStorage, setQStorage] = React.useState("50");
  const [qChat, setQChat] = React.useState("100");
  const [qVision, setQVision] = React.useState("20");
  const [qResearch, setQResearch] = React.useState("5");

  const [newName, setNewName] = React.useState("");
  const [newEmail, setNewEmail] = React.useState("");
  const [newDept, setNewDept] = React.useState("");
  const [newRole, setNewRole] = React.useState<UserRole>("employee");
  const [newPassword, setNewPassword] = React.useState("");

  const usersQuery = useQuery({
    queryKey: ["admin-users"],
    queryFn: () => adminUsersApi.list(),
  });

  const invalidateAll = () => {
    queryClient.invalidateQueries({ queryKey: ["admin-users"] });
    queryClient.invalidateQueries({ queryKey: ["admin-pending-count"] });
    queryClient.invalidateQueries({ queryKey: ["dashboard-overview"] });
  };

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
      invalidateAll();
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
      payload: {
        role?: UserRole;
        is_active?: boolean;
        quota_max_documents?: number;
        quota_max_storage_mb?: number;
        quota_daily_chat_messages?: number;
        quota_daily_image_analyses?: number;
        quota_daily_research_jobs?: number;
      };
    }) =>
      apiFetch<User>(`/admin/users/${id}`, {
        method: "PATCH",
        body: JSON.stringify(payload),
      }),
    onSuccess: () => {
      toast.success("User updated");
      setConfirmUser(null);
      setQuotaTarget(null);
      invalidateAll();
    },
    onError: (err) => {
      toast.error(err instanceof ApiClientError ? err.message : "Failed");
    },
  });

  const approveMutation = useMutation({
    mutationFn: ({ id, role, department }: { id: string; role: UserRole; department: string }) =>
      adminUsersApi.approve(id, {
        role,
        department,
        quota_max_documents: Number(qDocs) || 10,
        quota_max_storage_mb: Number(qStorage) || 50,
        quota_daily_chat_messages: Number(qChat) || 100,
        quota_daily_image_analyses: Number(qVision) || 20,
        quota_daily_research_jobs: Number(qResearch) || 5,
      }),
    onSuccess: () => {
      toast.success("Account approved");
      setApproveTarget(null);
      invalidateAll();
    },
    onError: (err) => {
      toast.error(err instanceof ApiClientError ? err.message : "Approval failed");
    },
  });

  const bulkApproveMutation = useMutation({
    mutationFn: (ids: string[]) => adminUsersApi.bulkApprove(ids, "employee"),
    onSuccess: (approved) => {
      toast.success(`Approved ${approved.length} account(s)`);
      setSelectedPendingIds([]);
      invalidateAll();
    },
    onError: (err) => {
      toast.error(err instanceof ApiClientError ? err.message : "Bulk approval failed");
    },
  });

  const rejectMutation = useMutation({
    mutationFn: (id: string) => adminUsersApi.reject(id),
    onSuccess: () => {
      toast.success("Access request rejected");
      invalidateAll();
    },
    onError: (err) => {
      toast.error(err instanceof ApiClientError ? err.message : "Reject failed");
    },
  });

  const pendingUsers = React.useMemo(
    () => (usersQuery.data ?? []).filter((u) => (u.status || "active") === "pending"),
    [usersQuery.data]
  );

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

  const openApproveModal = (u: User) => {
    setApproveTarget(u);
    setApproveRole("employee");
    setApproveDept(u.requested_department || u.department || "General");
    setQDocs(String(u.quota_max_documents ?? 10));
    setQStorage(String(u.quota_max_storage_mb ?? 50));
    setQChat(String(u.quota_daily_chat_messages ?? 100));
    setQVision(String(u.quota_daily_image_analyses ?? 20));
    setQResearch(String(u.quota_daily_research_jobs ?? 5));
  };

  const openQuotaModal = (u: User) => {
    setQuotaTarget(u);
    setQDocs(String(u.quota_max_documents ?? 10));
    setQStorage(String(u.quota_max_storage_mb ?? 50));
    setQChat(String(u.quota_daily_chat_messages ?? 100));
    setQVision(String(u.quota_daily_image_analyses ?? 20));
    setQResearch(String(u.quota_daily_research_jobs ?? 5));
  };

  const togglePendingSelect = (id: string) => {
    setSelectedPendingIds((prev) =>
      prev.includes(id) ? prev.filter((x) => x !== id) : [...prev, id]
    );
  };

  return (
    <AuthGuard allowedRoles={["admin"]}>
      <AppShell>
        <div className="space-y-6">
          <PageHeader
            breadcrumbs={[{ label: "Administration" }, { label: "Users" }]}
            title="User Management"
            description="Review signup requests, assign roles and departments, and tune per-user usage limits."
            actions={
              <Button type="button" size="sm" onClick={() => setCreateOpen(true)}>
                <UserPlus className="h-4 w-4" aria-hidden="true" />
                Create User
              </Button>
            }
          />

          {/* Pending Requests Queue */}
          <Card>
            <CardHeader className="flex flex-wrap flex-row items-center justify-between gap-3">
              <div className="flex items-center gap-2">
                <div>
                  <CardTitle className="flex items-center gap-2">
                    Pending Approval Requests
                    <Badge variant={pendingUsers.length > 0 ? "warning" : "secondary"}>
                      {pendingUsers.length}
                    </Badge>
                  </CardTitle>
                  <CardDescription>
                    Approve or reject new user signup requests before granting workspace access.
                  </CardDescription>
                </div>
              </div>
              {pendingUsers.length > 0 && (
                <Button
                  type="button"
                  size="sm"
                  disabled={selectedPendingIds.length === 0}
                  loading={bulkApproveMutation.isPending}
                  onClick={() => bulkApproveMutation.mutate(selectedPendingIds)}
                >
                  <CheckCircle2 className="h-4 w-4" aria-hidden="true" />
                  Approve Selected ({selectedPendingIds.length})
                </Button>
              )}
            </CardHeader>
            <CardContent>
              {pendingUsers.length === 0 ? (
                <p className="text-xs text-muted-foreground">
                  No pending access requests at the moment.
                </p>
              ) : (
                <Table>
                  <TableHeader>
                    <TableRow>
                      <TableHead className="w-10">
                        <input
                          type="checkbox"
                          aria-label="Select all pending requests"
                          checked={selectedPendingIds.length === pendingUsers.length}
                          onChange={(e) =>
                            setSelectedPendingIds(
                              e.target.checked ? pendingUsers.map((u) => u.id) : []
                            )
                          }
                        />
                      </TableHead>
                      <TableHead>Applicant</TableHead>
                      <TableHead>Requested Department</TableHead>
                      <TableHead className="text-right">Decision</TableHead>
                    </TableRow>
                  </TableHeader>
                  <TableBody>
                    {pendingUsers.map((u) => (
                      <TableRow key={u.id}>
                        <TableCell>
                          <input
                            type="checkbox"
                            aria-label={`Select ${u.email}`}
                            checked={selectedPendingIds.includes(u.id)}
                            onChange={() => togglePendingSelect(u.id)}
                          />
                        </TableCell>
                        <TableCell>
                          <div className="font-medium text-foreground">{u.name}</div>
                          <div className="text-xs text-muted-foreground">{u.email}</div>
                        </TableCell>
                        <TableCell>{u.requested_department || u.department}</TableCell>
                        <TableCell className="text-right">
                          <div className="flex justify-end gap-2">
                            <Button
                              type="button"
                              size="sm"
                              onClick={() => openApproveModal(u)}
                            >
                              <Check className="h-3.5 w-3.5" aria-hidden="true" />
                              Approve
                            </Button>
                            <Button
                              type="button"
                              size="sm"
                              variant="outline"
                              loading={rejectMutation.isPending}
                              onClick={() => rejectMutation.mutate(u.id)}
                            >
                              <XCircle className="h-3.5 w-3.5" aria-hidden="true" />
                              Reject
                            </Button>
                          </div>
                        </TableCell>
                      </TableRow>
                    ))}
                  </TableBody>
                </Table>
              )}
            </CardContent>
          </Card>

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
                    {filteredUsers.map((u) => {
                      const acctStatus = u.status || (u.is_active ? "active" : "disabled");
                      return (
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
                            <StatusChip
                              status={
                                acctStatus === "active"
                                  ? "active"
                                  : acctStatus === "pending"
                                  ? "queued"
                                  : "inactive"
                              }
                              label={
                                acctStatus === "active"
                                  ? "Active"
                                  : acctStatus === "pending"
                                  ? "Pending"
                                  : "Disabled"
                              }
                            />
                          </TableCell>
                          <TableCell className="text-right">
                            <div className="flex justify-end gap-1.5">
                              <Button
                                type="button"
                                size="sm"
                                variant="ghost"
                                onClick={() => openQuotaModal(u)}
                                aria-label={`Adjust usage limits for ${u.email}`}
                              >
                                <Sliders className="h-3.5 w-3.5" aria-hidden="true" />
                                Limits
                              </Button>
                              {acctStatus === "pending" ? (
                                <Button
                                  type="button"
                                  size="sm"
                                  onClick={() => openApproveModal(u)}
                                >
                                  Approve
                                </Button>
                              ) : (
                                <Button
                                  type="button"
                                  size="sm"
                                  variant="outline"
                                  onClick={() => setConfirmUser(u)}
                                >
                                  {u.is_active ? "Disable" : "Activate"}
                                </Button>
                              )}
                            </div>
                          </TableCell>
                        </TableRow>
                      );
                    })}
                  </TableBody>
                </Table>
              )}
            </CardContent>
          </Card>
        </div>

        {/* Approve Pending User Dialog */}
        <Dialog
          open={Boolean(approveTarget)}
          onClose={() => setApproveTarget(null)}
          title="Approve Access Request"
          description={approveTarget ? `Review department, role, and usage limits for ${approveTarget.email}.` : undefined}
        >
          {approveTarget && (
            <form
              onSubmit={(e) => {
                e.preventDefault();
                approveMutation.mutate({
                  id: approveTarget.id,
                  role: approveRole,
                  department: approveDept || approveTarget.department,
                });
              }}
              className="space-y-4"
            >
              <div className="grid gap-3 sm:grid-cols-2">
                <Input
                  id="approve-dept"
                  label="Department"
                  value={approveDept}
                  onChange={(e) => setApproveDept(e.target.value)}
                  required
                />
                <Select
                  id="approve-role"
                  label="Assigned Role"
                  value={approveRole}
                  onChange={(e) => setApproveRole(e.target.value as UserRole)}
                >
                  <option value="employee">employee</option>
                  <option value="manager">manager</option>
                  <option value="viewer">viewer</option>
                  <option value="admin">admin</option>
                </Select>
              </div>
              <div className="grid gap-3 sm:grid-cols-2">
                <Input id="app-q-docs" label="Max Documents" type="number" min={1} value={qDocs} onChange={(e) => setQDocs(e.target.value)} />
                <Input id="app-q-storage" label="Max Storage (MB)" type="number" min={1} value={qStorage} onChange={(e) => setQStorage(e.target.value)} />
                <Input id="app-q-chat" label="Daily Chat Limit" type="number" min={1} value={qChat} onChange={(e) => setQChat(e.target.value)} />
                <Input id="app-q-vision" label="Daily Image Analyses" type="number" min={1} value={qVision} onChange={(e) => setQVision(e.target.value)} />
                <Input id="app-q-research" label="Daily Research Jobs" type="number" min={1} value={qResearch} onChange={(e) => setQResearch(e.target.value)} />
              </div>
              <div className="flex justify-end gap-2 pt-2">
                <Button type="button" variant="outline" onClick={() => setApproveTarget(null)}>
                  Cancel
                </Button>
                <Button type="submit" loading={approveMutation.isPending}>
                  Approve Account
                </Button>
              </div>
            </form>
          )}
        </Dialog>

        {/* Edit User Quotas Dialog */}
        <Dialog
          open={Boolean(quotaTarget)}
          onClose={() => setQuotaTarget(null)}
          title="Adjust Usage Limits"
          description={quotaTarget ? `Override per-user limits for ${quotaTarget.email}.` : undefined}
        >
          {quotaTarget && (
            <form
              onSubmit={(e) => {
                e.preventDefault();
                updateMutation.mutate({
                  id: quotaTarget.id,
                  payload: {
                    quota_max_documents: Number(qDocs) || 10,
                    quota_max_storage_mb: Number(qStorage) || 50,
                    quota_daily_chat_messages: Number(qChat) || 100,
                    quota_daily_image_analyses: Number(qVision) || 20,
                    quota_daily_research_jobs: Number(qResearch) || 5,
                  },
                });
              }}
              className="space-y-4"
            >
              <div className="grid gap-3 sm:grid-cols-2">
                <Input id="edit-q-docs" label="Max Documents" type="number" min={1} value={qDocs} onChange={(e) => setQDocs(e.target.value)} />
                <Input id="edit-q-storage" label="Max Storage (MB)" type="number" min={1} value={qStorage} onChange={(e) => setQStorage(e.target.value)} />
                <Input id="edit-q-chat" label="Daily Chat Limit" type="number" min={1} value={qChat} onChange={(e) => setQChat(e.target.value)} />
                <Input id="edit-q-vision" label="Daily Image Analyses" type="number" min={1} value={qVision} onChange={(e) => setQVision(e.target.value)} />
                <Input id="edit-q-research" label="Daily Research Jobs" type="number" min={1} value={qResearch} onChange={(e) => setQResearch(e.target.value)} />
              </div>
              <div className="flex justify-end gap-2 pt-2">
                <Button type="button" variant="outline" onClick={() => setQuotaTarget(null)}>
                  Cancel
                </Button>
                <Button type="submit" loading={updateMutation.isPending}>
                  Save Limits
                </Button>
              </div>
            </form>
          )}
        </Dialog>

        {/* Create User Dialog */}
        <Dialog
          open={createOpen}
          onClose={() => setCreateOpen(false)}
          title="Create User Account"
          description="Provision an active account with an initial role."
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
              minLength={10}
              placeholder="Minimum 10 characters"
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
          title={confirmUser?.is_active ? "Disable User" : "Activate User"}
        >
          {confirmUser && (
            <div className="space-y-4">
              <p className="text-sm text-foreground">
                {confirmUser.is_active
                  ? `Disable workspace access for ${confirmUser.name} (${confirmUser.email})?`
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
