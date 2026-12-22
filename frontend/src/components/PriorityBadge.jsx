export default function PriorityBadge({ priority }) {
  return <span className={`ds-status badge badge-${priority}`} data-priority={priority}>{priority}</span>
}
