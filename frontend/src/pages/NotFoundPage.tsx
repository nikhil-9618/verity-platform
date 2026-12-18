import { Link } from 'react-router-dom';
import { FileQuestion } from 'lucide-react';
import { EmptyState, panelClass } from '../components/ui';

export function NotFoundPage() {
  return (
    <div className={panelClass('p-6')}>
      <EmptyState
        icon={FileQuestion}
        title="Page not found"
        description="The page you requested does not exist in this workspace."
        action={
          <Link to="/" className="inline-flex items-center rounded-lg border border-slate-700 bg-slate-800/60 px-3 py-2 text-xs text-slate-100 hover:border-slate-500">
            Return to dashboard
          </Link>
        }
      />
    </div>
  );
}
