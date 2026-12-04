import { describe, expect, it } from "vitest";

import { createAnonymousSessionState } from "../../sessionClient.js";
import { projectApplicationShell } from "./applicationShellAdapter";

describe("application shell legacy adapter", () => {
  it("projects anonymous state without exposing legacy internals", () => {
    const projection = projectApplicationShell({
      sessionState: createAnonymousSessionState(),
      requestedView: "operations",
    });

    expect(projection).toMatchObject({
      authenticated: false,
      currentView: "login",
      operationsVisible: false,
    });
    expect(projection.allowedViews).toEqual(["login"]);
    expect(projection.navigation).toEqual([]);
  });

  it("projects the admitted hierarchy and stable route paths", () => {
    const projection = projectApplicationShell({
      sessionState: {
        status: "authenticated",
        scopes: [],
        roles: ["member"],
      },
      requestedView: "projects",
    });

    expect(projection.currentView).toBe("projects");
    expect(projection.navigation).toEqual(expect.arrayContaining([
      expect.objectContaining({
        kind: "GROUP",
        id: "project",
        children: expect.arrayContaining([
          expect.objectContaining({ path: "/projects", view: "projects" }),
          expect.objectContaining({ path: "/project-applications", view: "project-applications" }),
        ]),
      }),
    ]));
  });
});
