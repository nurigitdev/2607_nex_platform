import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it, vi } from "vitest";

import { App } from "./App";
import type { SessionState } from "./domain/session";
import type { SessionClientPort } from "./legacyAdapters/sessionAdapter";

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

const memberSession: SessionState = {
  status: "authenticated",
  sessionId: "session-1",
  tenantRef: { type: "oa.tenant", id: "VO00" },
  subjectRef: { type: "oa.user", id: "employee-1" },
  scopes: [],
  roles: ["member"],
};

function sessionClient({
  currentSession,
  loginResult = memberSession,
  loginError,
}: {
  readonly currentSession?: SessionState;
  readonly loginResult?: SessionState;
  readonly loginError?: Error & { status?: string };
} = {}) {
  const anonymous: SessionState = {
    status: "anonymous",
    scopes: [],
    roles: [],
    reason: "not_authenticated",
  };
  const loggedOut: SessionState = { ...anonymous, reason: "logout" };
  const login = vi.fn(async () => {
    if (loginError) throw loginError;
    return loginResult;
  });
  const client: SessionClientPort = {
    getCurrentSession: vi.fn(async () => currentSession ?? anonymous),
    login,
    logout: vi.fn(async () => loggedOut),
  };
  return { client, login };
}

describe("modern application foundation", () => {
  it("redirects an anonymous visitor to the login route", async () => {
    window.history.pushState({}, "", "/workspace");
    render(<App />);

    expect(await screen.findByRole("heading", { name: "사번 로그인" })).toBeTruthy();
    expect(screen.getByText("NeX AE")).toBeTruthy();
    expect(window.location.pathname).toBe("/login");
  });

  it("renders an authenticated application route", async () => {
    window.history.pushState({}, "", "/documents");
    render(<App initialSession={memberSession} />);

    expect(await screen.findByRole("heading", { name: "문서" })).toBeTruthy();
    expect(screen.getByRole("navigation", { name: "주요 탐색" })).toBeTruthy();
  });

  it("admits the additive Project route without changing existing paths", async () => {
    window.history.pushState({}, "", "/projects");
    render(<App initialSession={memberSession} />);

    expect(await screen.findByRole("heading", { name: "내 Project" })).toBeTruthy();
    expect(screen.getByRole("link", { name: "내 Project" })).toBeTruthy();
    expect(window.location.pathname).toBe("/projects");
  });

  it("guards operations routes by the legacy role policy", async () => {
    window.history.pushState({}, "", "/operations");
    render(<App initialSession={memberSession} />);

    expect(await screen.findByRole("heading", { name: "작업 공간" })).toBeTruthy();
    expect(screen.queryByRole("link", { name: "운영/진단" })).toBeNull();
    expect(window.location.pathname).toBe("/workspace");
  });

  it("allows an operator to enter the operations route", async () => {
    window.history.pushState({}, "", "/operations");
    render(<App initialSession={{ ...memberSession, roles: ["operator"] }} />);

    expect(await screen.findByRole("heading", { name: "운영/진단" })).toBeTruthy();
    expect(screen.getByRole("link", { name: "운영/진단" })).toBeTruthy();
  });

  it.each([
    { roles: ["employee"], scopes: [] },
    { roles: ["tenant-admin"], scopes: ["tenant:identity:admin"] },
  ])("guards SELF menu and direct URL without HR scope: $roles", async authority => {
    window.history.pushState({}, "", "/attendance");
    render(<App initialSession={{ ...memberSession, ...authority }} />);

    expect(await screen.findByRole("heading", { name: "작업 공간" })).toBeTruthy();
    expect(window.location.pathname).toBe("/workspace");
    expect(screen.queryByRole("link", { name: "내 근태" })).toBeNull();
    expect(screen.queryByRole("heading", { name: "내 근태" })).toBeNull();
  });

  it("admits SELF without granting attendance operations", async () => {
    window.history.pushState({}, "", "/attendance");
    render(<App initialSession={{ ...memberSession, scopes: ["hr:attendance:self:read"] }} />);

    expect(await screen.findByRole("heading", { name: "내 근태" })).toBeTruthy();
    expect(window.location.pathname).toBe("/attendance");
    expect(screen.getByRole("link", { name: "내 근태" })).toBeTruthy();
    expect(screen.queryByRole("link", { name: "근태 운영" })).toBeNull();
  });

  it("keeps requested-route login but refuses a revoked SELF destination", async () => {
    const user = userEvent.setup();
    const { client } = sessionClient({ loginResult: memberSession });
    window.history.pushState({}, "", "/attendance");
    render(<App sessionClient={client} />);

    await user.type(await screen.findByLabelText(/^사번\s*\*?$/), "EMP-SELF");
    await user.type(screen.getByLabelText(/^비밀번호\s*\*?$/), "unit-password{Enter}");
    expect(await screen.findByRole("heading", { name: "작업 공간" })).toBeTruthy();
    expect(window.location.pathname).toBe("/workspace");
    expect(screen.queryByRole("link", { name: "내 근태" })).toBeNull();
  });

  it("admits administration navigation from server-issued scopes", async () => {
    const tenantAdmin = {
      ...memberSession,
      scopes: ["workspace:use", "tenant:identity:admin"],
    };
    window.history.pushState({}, "", "/workspace");
    render(<App initialSession={tenantAdmin} />);

    const group = await screen.findByRole("button", { name: "관리" });
    await userEvent.click(group);
    expect(screen.getByRole("link", { name: "Tenant 관리" })).toBeTruthy();
    expect(screen.queryByRole("link", { name: "Platform 관리" })).toBeNull();
    expect(screen.queryByRole("link", { name: "운영/진단" })).toBeNull();
  });

  it("denies a direct administration URL when the session scope is absent", async () => {
    window.history.pushState({}, "", "/tenant-administration");
    render(<App initialSession={memberSession} />);

    expect(await screen.findByRole("heading", { name: "작업 공간" })).toBeTruthy();
    expect(window.location.pathname).toBe("/workspace");
  });

  it("returns an unknown authenticated route to the workspace", async () => {
    window.history.pushState({}, "", "/not-a-route");
    render(<App initialSession={memberSession} />);

    expect(await screen.findByRole("heading", { name: "작업 공간" })).toBeTruthy();
    expect(window.location.pathname).toBe("/workspace");
  });

  it("keeps the core navigation available for compact viewports", async () => {
    const user = userEvent.setup();
    window.history.pushState({}, "", "/workspace");
    vi.stubGlobal("matchMedia", (query: string) => ({
      matches: query === "(max-width: 760px)",
      media: query,
      onchange: null,
      addEventListener: () => undefined,
      removeEventListener: () => undefined,
      addListener: () => undefined,
      removeListener: () => undefined,
      dispatchEvent: () => false,
    }));
    render(<App initialSession={memberSession} />);

    const trigger = await screen.findByRole("button", { name: "메뉴 열기" });
    expect(screen.queryByRole("navigation", { name: "주요 탐색" })).toBeNull();
    await user.click(trigger);
    expect(screen.getByRole("link", { name: "워크스페이스" })).toBeTruthy();
    expect(screen.getByRole("button", { name: "Project" })).toBeTruthy();
    expect(screen.getByRole("button", { name: "전자결재" })).toBeTruthy();
    expect(screen.getByRole("button", { name: "문서" })).toBeTruthy();
    await user.keyboard("{Escape}");
    await waitFor(() => expect(screen.queryByRole("navigation", { name: "주요 탐색" })).toBeNull());
    expect(trigger).toHaveFocus();
  });

  it("closes compact navigation after a child route transition", async () => {
    const user = userEvent.setup();
    vi.stubGlobal("matchMedia", (query: string) => ({
      matches: query === "(max-width: 760px)", media: query, onchange: null,
      addEventListener: () => undefined, removeEventListener: () => undefined,
      addListener: () => undefined, removeListener: () => undefined,
      dispatchEvent: () => false,
    }));
    window.history.pushState({}, "", "/workspace");
    render(<App initialSession={memberSession} />);

    await user.click(await screen.findByRole("button", { name: "메뉴 열기" }));
    await user.click(screen.getByRole("button", { name: "Project" }));
    await user.click(screen.getByRole("link", { name: "내 Project" }));
    expect(await screen.findByRole("heading", { name: "내 Project" })).toBeTruthy();
    await waitFor(() => expect(screen.queryByRole("navigation", { name: "주요 탐색" })).toBeNull());
  });

  it("groups electronic approval routes and expands the current parent", async () => {
    const user = userEvent.setup();
    window.history.pushState({}, "", "/workspace");
    render(<App initialSession={memberSession} />);

    const group = await screen.findByRole("button", { name: "전자결재" });
    expect(group.getAttribute("aria-expanded")).toBe("false");
    await user.click(group);
    expect(group.getAttribute("aria-expanded")).toBe("true");
    expect(screen.getByRole("link", { name: "품의서" })).toBeTruthy();
    expect(screen.getByRole("link", { name: "전자결재 문서" })).toBeTruthy();
    expect(screen.getByRole("link", { name: "승인함" })).toBeTruthy();
  });

  it("automatically expands the group that owns the current route", async () => {
    window.history.pushState({}, "", "/approvals");
    render(<App initialSession={memberSession} />);

    expect(await screen.findByRole("heading", { name: "승인함" })).toBeTruthy();
    expect(screen.getByRole("button", { name: "전자결재" }).getAttribute("aria-expanded")).toBe("true");
    expect(screen.getByRole("link", { name: "승인함" }).getAttribute("aria-current")).toBe("page");
  });

  it("submits the existing credential contract and activates the requested route", async () => {
    const user = userEvent.setup();
    const { client, login } = sessionClient();
    window.history.pushState({}, "", "/approvals");
    render(<App sessionClient={client} tenantId="VO00" />);

    await user.type(await screen.findByLabelText(/^사번\s*\*?$/), "EMP-1001");
    await user.type(screen.getByLabelText(/^비밀번호\s*\*?$/), "Nuri1004!{Enter}");

    expect(await screen.findByRole("heading", { name: "승인함" })).toBeTruthy();
    expect(screen.getByText("EMP-1001")).toBeTruthy();
    expect(login).toHaveBeenCalledWith({
      tenant_id: "VO00",
      employee_id: "EMP-1001",
      password: "Nuri1004!",
      ttl_seconds: 3600,
    });
  });

  it("preserves one admitted interaction recovery target across session bootstrap", async () => {
    const interactionId = "c2fa1352-147b-4fc7-8ce4-9c6496bd554b";
    const { client } = sessionClient({ currentSession: memberSession });
    window.history.pushState({}, "", `/workspace?interaction_id=${interactionId}`);

    render(<App sessionClient={client} />);

    expect(await screen.findByRole("heading", { name: "작업 공간" })).toBeTruthy();
    expect(window.location.pathname).toBe("/workspace");
    expect(window.location.search).toBe(`?interaction_id=${interactionId}`);
  });

  it("drops malformed or mixed recovery parameters during session bootstrap", async () => {
    const { client } = sessionClient({ currentSession: memberSession });
    window.history.pushState(
      {},
      "",
      "/workspace?interaction_id=not-an-interaction&redirect=https%3A%2F%2Fexample.invalid",
    );

    render(<App sessionClient={client} />);

    expect(await screen.findByRole("heading", { name: "작업 공간" })).toBeTruthy();
    expect(window.location.pathname).toBe("/workspace");
    expect(window.location.search).toBe("");
  });

  it("validates fields without submitting credential material", async () => {
    const user = userEvent.setup();
    const { client, login } = sessionClient();
    window.history.pushState({}, "", "/login");
    render(<App sessionClient={client} />);

    await user.click(await screen.findByRole("button", { name: "로그인" }));

    expect(screen.getByText("사번을 입력해 주세요.")).toBeTruthy();
    expect(screen.getByText("비밀번호를 입력해 주세요.")).toBeTruthy();
    expect(login).not.toHaveBeenCalled();
  });

  it("maps invalid credentials and clears the password field", async () => {
    const user = userEvent.setup();
    const error = Object.assign(new Error("unauthorized"), { status: "HTTP_401" });
    const { client } = sessionClient({ loginError: error });
    window.history.pushState({}, "", "/login");
    render(<App sessionClient={client} />);

    await user.type(await screen.findByLabelText(/^사번\s*\*?$/), "EMP-1001");
    const password = screen.getByLabelText(/^비밀번호\s*\*?$/) as HTMLInputElement;
    await user.type(password, "wrong-password{Enter}");

    expect(await screen.findByRole("alert")).toHaveTextContent("사번 또는 비밀번호를 확인해 주세요.");
    expect(password.value).toBe("");
    expect(document.body.textContent).not.toContain("wrong-password");
  });

  it("supports password visibility and Caps Lock indication", async () => {
    const user = userEvent.setup();
    const { client } = sessionClient();
    window.history.pushState({}, "", "/login");
    render(<App sessionClient={client} />);

    const password = await screen.findByLabelText(/^비밀번호\s*\*?$/) as HTMLInputElement;
    expect(password.type).toBe("password");
    await user.click(screen.getByRole("button", { name: "비밀번호 보기" }));
    expect(password.type).toBe("text");
    const keyboardEvent = new KeyboardEvent("keydown", { key: "A", bubbles: true });
    Object.defineProperty(keyboardEvent, "getModifierState", { value: () => true });
    fireEvent(password, keyboardEvent);
    expect(screen.getByRole("status")).toHaveTextContent("Caps Lock이 켜져 있습니다.");
  });

  it("clears the local session immediately on logout", async () => {
    const user = userEvent.setup();
    const { client } = sessionClient();
    window.history.pushState({}, "", "/workspace");
    render(<App initialSession={memberSession} sessionClient={client} />);

    await user.click(await screen.findByRole("button", { name: "로그아웃" }));

    expect(await screen.findByRole("heading", { name: "사번 로그인" })).toBeTruthy();
    await waitFor(() => expect(window.location.pathname).toBe("/login"));
  });

  it("shows an expiration message without technical session metadata", async () => {
    window.history.pushState({}, "", "/workspace");
    render(<App initialSession={{ ...memberSession, status: "expired", reason: "expired" }} />);

    expect(await screen.findByRole("alert")).toHaveTextContent("세션이 만료되었습니다.");
    expect(document.body.textContent).not.toContain("READY_FOR_LOGIN");
    expect(document.body.textContent).not.toContain("session schema");
    expect(screen.queryByLabelText("테넌트")).toBeNull();
  });
});
