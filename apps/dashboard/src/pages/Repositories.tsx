import { FolderGit2 } from 'lucide-react';
import { useQuery } from '@tanstack/react-query';
import PageHeader from '../components/PageHeader';
import { EmptyState, ErrorState, LoadingState } from '../components/QueryStates';
import { dashboardApi } from '../lib/api';

export default function RepositoriesPage() {
  const repositoriesQuery = useQuery({
    queryKey: ['dashboard', 'repositories'],
    queryFn: dashboardApi.repositories,
  });

  return (
    <>
      <PageHeader
        eyebrow="CODE INTELLIGENCE"
        title="Repositories"
        description="Indexed repositories and their files, AST chunks, symbols, imports and references."
        action={<button className="button-secondary" onClick={() => void repositoriesQuery.refetch()} type="button">Refresh</button>}
      />
      {repositoriesQuery.isLoading ? <LoadingState message="Loading repository index metrics…" /> : null}
      {repositoriesQuery.isError ? (
        <ErrorState
          message={repositoriesQuery.error instanceof Error ? repositoriesQuery.error.message : 'Could not load repositories.'}
          onRetry={() => void repositoriesQuery.refetch()}
        />
      ) : null}
      {repositoriesQuery.data ? (
        repositoriesQuery.data.items.length ? (
          <div className="repo-grid">
            {repositoriesQuery.data.items.map((repository) => (
              <article className="panel repo-card" key={repository.id}>
                <div className="repo-top">
                  <div className="repo-icon"><FolderGit2 size={20} /></div>
                  <span className="status-pill status-success"><span /> Indexed</span>
                </div>
                <h2>{repository.full_name}</h2>
                <p>{repository.default_branch ? `Default branch: ${repository.default_branch}` : 'Default branch not recorded'}</p>
                <div className="repo-count-grid">
                  <div><strong>{repository.indexed_file_count.toLocaleString()}</strong><span>Files</span></div>
                  <div><strong>{repository.chunk_count.toLocaleString()}</strong><span>AST chunks</span></div>
                  <div><strong>{repository.symbol_count.toLocaleString()}</strong><span>Symbols</span></div>
                  <div><strong>{repository.import_count.toLocaleString()}</strong><span>Imports</span></div>
                  <div><strong>{repository.reference_count.toLocaleString()}</strong><span>References</span></div>
                </div>
                <div className="repo-updated">
                  <span>Last commit</span>
                  <strong className="mono-cell">{repository.last_indexed_sha ? `${repository.last_indexed_sha.slice(0, 8)}…` : '—'}</strong>
                  <span>Updated {repository.updated_at ? new Date(repository.updated_at).toLocaleDateString() : '—'}</span>
                </div>
              </article>
            ))}
          </div>
        ) : (
          <EmptyState icon={<FolderGit2 size={25} />} title="No repositories indexed" description="Connect a repository and run the Phase 2 indexing workflow to see its AST intelligence counts here." />
        )
      ) : null}
    </>
  );
}
