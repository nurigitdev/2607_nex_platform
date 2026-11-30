import { useQuery } from "@tanstack/react-query";
import { RefreshCw } from "lucide-react";
import { useMemo, useState } from "react";

import type {
  OwnerProject,
  ProjectClientPort,
  ProjectStatus,
} from "../../app/api/projectClientPort";
import { Button, EmptyState, Input, StatusPill } from "../../design-system/components";
import styles from "./ProjectPage.module.css";

export function ProjectPage({ client }: { readonly client: ProjectClientPort | null }) {
  const [search, setSearch] = useState("");
  const projects = useQuery({
    queryKey: ["owner-projects", client?.clientMode],
    queryFn: () => client!.listMine(),
    enabled: client !== null,
  });
  const filtered = useMemo(() => {
    const term = search.trim().toLocaleLowerCase("ko-KR");
    return (projects.data ?? []).filter(project => !term
      || `${project.projectCode} ${project.name}`.toLocaleLowerCase("ko-KR").includes(term));
  }, [projects.data, search]);

  return (
    <section className={styles.page} aria-labelledby="projects-title">
      <header className={styles.header}>
        <div><p>Project</p><h1 id="projects-title">내 Project</h1></div>
        <Button
          variant="secondary"
          size="sm"
          leadingIcon={<RefreshCw aria-hidden="true" size={16} />}
          disabled={!client || projects.isFetching}
          onClick={() => void projects.refetch()}
        >새로고침</Button>
      </header>
      {!client || projects.isError ? (
        <div className={styles.notice} role="alert">Project 목록을 불러오지 못했습니다.</div>
      ) : null}
      {client && projects.isPending ? <div className={styles.notice} role="status">Project 목록을 확인하고 있습니다.</div> : null}
      {client && !projects.isPending && !projects.isError ? (
        <>
          <div className={styles.toolbar}>
            <Input
              label="Project 검색"
              placeholder="Project Code 또는 이름"
              value={search}
              onChange={event => setSearch(event.target.value)}
            />
            <span aria-live="polite">{filtered.length}건</span>
          </div>
          {filtered.length ? <ProjectTable projects={filtered} /> : (
            <EmptyState
              title={search ? "검색 결과가 없습니다" : "참여 중인 Project가 없습니다"}
              description={search ? "Project Code나 이름을 다시 확인해 주세요." : "ACTIVE 멤버십이 부여된 Project가 여기에 표시됩니다."}
            />
          )}
        </>
      ) : null}
    </section>
  );
}

function ProjectTable({ projects }: { readonly projects: readonly OwnerProject[] }) {
  return <div className={styles.tableFrame}><table className={styles.table}>
    <thead><tr><th>Project Code</th><th>Project</th><th>상태</th><th>목적</th><th>역할</th><th>기간</th><th>통화</th></tr></thead>
    <tbody>{projects.map(project => <tr key={project.projectId}>
      <td><strong>{project.projectCode}</strong></td>
      <td>{project.name}</td>
      <td><StatusPill tone={statusTone(project.status)}>{statusLabel(project.status)}</StatusPill></td>
      <td>{purposeLabel(project.purposeType)}</td>
      <td>{roleLabel(project.membershipRole)}</td>
      <td>{dateRange(project)}</td>
      <td>{project.currency}</td>
    </tr>)}</tbody>
  </table></div>;
}

function statusLabel(value: ProjectStatus) {
  return ({ ACTIVE: "진행", INACTIVE: "비활성", CLOSING: "종료 중", CLOSED: "종료" } as const)[value];
}

function statusTone(value: ProjectStatus): "success" | "warning" | "neutral" {
  if (value === "ACTIVE") return "success";
  if (value === "CLOSING") return "warning";
  return "neutral";
}

function purposeLabel(value: OwnerProject["purposeType"]) {
  return value ? ({ D: "개발", M: "제조", S: "영업", O: "운영", I: "투자", G: "경영" } as const)[value] : "-";
}

function roleLabel(value: OwnerProject["membershipRole"]) {
  return ({ OWNER: "Owner", MANAGER: "PM", MEMBER: "Member", VIEWER: "Viewer" } as const)[value];
}

function dateRange(project: OwnerProject) {
  if (!project.startDate && !project.endDate) return "-";
  return `${project.startDate ?? "-"} – ${project.endDate ?? "진행 중"}`;
}
