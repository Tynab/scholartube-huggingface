"use client";

import { Loader2, ShieldCheck } from "lucide-react";
import { useEffect, useState } from "react";

import { listUsers, updateUserRole } from "@/lib/api";
import { toErrorMessage } from "@/lib/format";
import type { UserRead, UserRole } from "@/types/api";

const ROLES: UserRole[] = ["student", "instructor", "admin"];

/** Lets an admin see users and change their role (the user then signs in again). */
export function AdminPanel({ currentUser, token }: { currentUser: UserRead; token: string }) {
  const [users, setUsers] = useState<UserRead[] | null>(null);
  const [savingId, setSavingId] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    let cancelled = false;
    listUsers(token)
      .then((result) => {
        if (!cancelled) setUsers(result);
      })
      .catch((exception: unknown) => {
        if (!cancelled) setError(toErrorMessage(exception));
      });
    return () => {
      cancelled = true;
    };
  }, [token]);

  async function changeRole(user: UserRead, role: UserRole) {
    setSavingId(user.id);
    setError(null);
    try {
      const updated = await updateUserRole(user.id, role, token);
      setUsers((current) => current?.map((item) => (item.id === updated.id ? updated : item)) ?? current);
    } catch (exception) {
      setError(toErrorMessage(exception));
    } finally {
      setSavingId(null);
    }
  }

  return (
    <section className="rolePanel adminPanel" aria-label="Admin console">
      <strong>
        <ShieldCheck size={16} /> Admin console
      </strong>
      {error ? <p className="mutedCopy" role="alert">{error}</p> : null}
      {users === null && !error ? <Loader2 className="spin" size={16} /> : null}
      {users ? (
        <table>
          <thead>
            <tr>
              <th scope="col">User</th>
              <th scope="col">Role</th>
            </tr>
          </thead>
          <tbody>
            {users.map((user) => (
              <tr key={user.id}>
                <td>
                  {user.name}
                  <br />
                  <small>{user.email}</small>
                </td>
                <td>
                  <select
                    aria-label={`Role of ${user.name}`}
                    value={user.role}
                    disabled={savingId !== null || user.id === currentUser.id}
                    onChange={(event) => void changeRole(user, event.target.value as UserRole)}
                  >
                    {ROLES.map((role) => (
                      <option key={role} value={role}>
                        {role}
                      </option>
                    ))}
                  </select>
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      ) : null}
    </section>
  );
}
