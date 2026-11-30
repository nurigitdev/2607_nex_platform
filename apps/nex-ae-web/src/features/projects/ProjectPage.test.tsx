import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { cleanup, render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it } from "vitest";

import type { OwnerProject, ProjectClientPort } from "../../app/api/projectClientPort";
import { ProjectPage } from "./ProjectPage";

afterEach(cleanup);

describe("owner-scoped project page", () => {
  it("renders Project Code as the primary identity without UUID exposure", async () => {
    const view = renderPage(client(PROJECTS));
    expect(await screen.findByRole("heading", { name: "내 Project" })).toBeInTheDocument();
    expect(await screen.findByText("VO00D260001")).toBeInTheDocument();
    expect(screen.getByText("제품 개발")).toBeInTheDocument();
    expect(screen.getByText("PM")).toBeInTheDocument();
    expect(view.container.textContent).not.toContain(PROJECTS[0].projectId);
  });

  it("filters by code and name and shows an owner-safe empty state", async () => {
    const user = userEvent.setup();
    renderPage(client(PROJECTS));
    await screen.findByText("제품 개발");
    await user.type(screen.getByLabelText("Project 검색"), "운영");
    expect(screen.queryByText("제품 개발")).not.toBeInTheDocument();
    expect(screen.getByText("운영 개선")).toBeInTheDocument();
    await user.clear(screen.getByLabelText("Project 검색"));
    await user.type(screen.getByLabelText("Project 검색"), "없는 Project");
    expect(screen.getByText("검색 결과가 없습니다")).toBeInTheDocument();
  });

  it("does not expose create or membership mutation controls", async () => {
    renderPage(client(PROJECTS));
    await screen.findByText("제품 개발");
    expect(screen.queryByRole("button", { name: /추가|생성|수정|삭제/ })).not.toBeInTheDocument();
  });
});

function renderPage(source: ProjectClientPort | null) {
  const queryClient = new QueryClient({ defaultOptions: { queries: { retry: false, gcTime: 0 } } });
  return render(<QueryClientProvider client={queryClient}><ProjectPage client={source} /></QueryClientProvider>);
}

function client(projects: readonly OwnerProject[]): ProjectClientPort {
  return { clientMode: "fetch", listMine: async () => projects };
}

const PROJECTS: readonly OwnerProject[] = [
  {
    projectId: "d1d9c8c9-4d39-44f1-bfca-e6d8982b923c",
    projectCode: "VO00D260001",
    name: "제품 개발",
    purposeType: "D",
    status: "ACTIVE",
    startDate: "2026-11-01",
    endDate: null,
    currency: "KRW",
    membershipRole: "MANAGER",
  },
  {
    projectId: "6dfbd6e0-783f-4dbd-a542-b878ebfd6841",
    projectCode: "VO00O260002",
    name: "운영 개선",
    purposeType: "O",
    status: "CLOSING",
    startDate: null,
    endDate: null,
    currency: "KRW",
    membershipRole: "MEMBER",
  },
];
