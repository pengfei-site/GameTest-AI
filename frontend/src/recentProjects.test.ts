import { afterEach, beforeEach, describe, expect, it } from "vitest";
import {
  getRecentProjectIds,
  recordRecentProjectVisit,
} from "./recentProjects";

describe("recent project history", () => {
  beforeEach(() => {
    window.localStorage.clear();
  });

  afterEach(() => {
    window.localStorage.clear();
  });

  it("records newest visits first and moves repeated visits to the front", () => {
    recordRecentProjectVisit("org-a", "project-a");
    recordRecentProjectVisit("org-a", "project-b");
    recordRecentProjectVisit("org-a", "project-a");

    expect(getRecentProjectIds("org-a")).toEqual(["project-a", "project-b"]);
  });

  it("keeps recent project history isolated by organization", () => {
    recordRecentProjectVisit("org-a", "project-a");
    recordRecentProjectVisit("org-b", "project-b");

    expect(getRecentProjectIds("org-a")).toEqual(["project-a"]);
    expect(getRecentProjectIds("org-b")).toEqual(["project-b"]);
  });

  it("keeps at most eight recent projects", () => {
    for (let index = 1; index <= 10; index += 1) {
      recordRecentProjectVisit("org-a", `project-${index}`);
    }

    expect(getRecentProjectIds("org-a")).toEqual([
      "project-10",
      "project-9",
      "project-8",
      "project-7",
      "project-6",
      "project-5",
      "project-4",
      "project-3",
    ]);
  });

  it("returns an empty list for missing or malformed storage", () => {
    expect(getRecentProjectIds(null)).toEqual([]);
    window.localStorage.setItem("gametest-recent-projects:org-a", "{bad-json");
    expect(getRecentProjectIds("org-a")).toEqual([]);
  });
});
