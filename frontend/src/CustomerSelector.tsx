import { useEffect, useState } from "react";

import { listProjects, type ProjectOption } from "./api/projects";

type CustomerSelectorProps = {
  projectId: string;
  onProjectIdChange: (projectId: string) => void;
  onProjectChange?: (project: ProjectOption | null) => void;
};

function CustomerSelector({
  projectId,
  onProjectIdChange,
  onProjectChange,
}: CustomerSelectorProps) {
  const [projects, setProjects] = useState<ProjectOption[]>([]);
  const [error, setError] = useState<string | null>(null);
  const [isLoading, setIsLoading] = useState(false);

  useEffect(() => {
    let active = true;
    setIsLoading(true);
    listProjects()
      .then((options) => {
        if (!active) return;
        setProjects(options);
        setError(null);
      })
      .catch((requestError: unknown) => {
        if (!active) return;
        setError(requestError instanceof Error ? requestError.message : "Unable to load projects");
      })
      .finally(() => {
        if (active) setIsLoading(false);
      });
    return () => {
      active = false;
    };
  }, []);

  function handleChange(nextId: string) {
    onProjectIdChange(nextId);
    if (onProjectChange) {
      onProjectChange(projects.find((project) => project.id === nextId) ?? null);
    }
  }

  return (
    <label className="field">
      <span>Customer / Project</span>
      <select
        value={projectId}
        onChange={(event) => handleChange(event.target.value)}
        disabled={isLoading}
      >
        <option value="">
          {isLoading ? "Loading projects..." : "Select a customer / project"}
        </option>
        {projects.map((project) => (
          <option key={project.id} value={project.id}>
            {project.label}
          </option>
        ))}
      </select>
      {error ? <span className="error-text">{error}</span> : null}
    </label>
  );
}

export default CustomerSelector;
