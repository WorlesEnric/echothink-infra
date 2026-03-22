"use client";

import * as React from "react";

const WORKSPACE_STORAGE_KEY = "taskcenter_workspace_id";
const DEFAULT_WORKSPACE_ID = "00000000-0000-0000-0000-000000000000";

type WorkspaceContextValue = {
  workspaceId: string;
  setWorkspaceId: (workspaceId: string) => void;
};

const WorkspaceContext = React.createContext<WorkspaceContextValue | undefined>(
  undefined,
);

export function WorkspaceProvider({
  children,
}: {
  children: React.ReactNode;
}) {
  const [workspaceId, setWorkspaceIdState] = React.useState(DEFAULT_WORKSPACE_ID);

  React.useEffect(() => {
    const storedWorkspaceId = window.localStorage
      .getItem(WORKSPACE_STORAGE_KEY)
      ?.trim();

    if (storedWorkspaceId) {
      setWorkspaceIdState(storedWorkspaceId);
      return;
    }

    window.localStorage.setItem(WORKSPACE_STORAGE_KEY, DEFAULT_WORKSPACE_ID);
  }, []);

  const setWorkspaceId = React.useCallback((nextWorkspaceId: string) => {
    setWorkspaceIdState(nextWorkspaceId);
    window.localStorage.setItem(WORKSPACE_STORAGE_KEY, nextWorkspaceId);
  }, []);

  const value = React.useMemo(
    () => ({ workspaceId, setWorkspaceId }),
    [workspaceId, setWorkspaceId],
  );

  return (
    <WorkspaceContext.Provider value={value}>
      {children}
    </WorkspaceContext.Provider>
  );
}

export function useWorkspace() {
  const context = React.useContext(WorkspaceContext);

  if (!context) {
    throw new Error("useWorkspace must be used within a WorkspaceProvider");
  }

  return context;
}
