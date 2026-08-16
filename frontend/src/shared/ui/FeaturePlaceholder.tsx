interface FeaturePlaceholderProps {
  title: string;
  builtInModule: string;
  description: string;
}

/** Every v1 feature route renders one of these until its owning module (M32-M35)
 * replaces it with the real view. Keeping the placeholder visible and routed —
 * rather than a blank page or a missing route — is what proves the skeleton's
 * navigation actually works end to end right now. */
export function FeaturePlaceholder({ title, builtInModule, description }: FeaturePlaceholderProps) {
  return (
    <div className="max-w-2xl">
      <h2 className="text-xl font-semibold text-white">{title}</h2>
      <p className="mt-2 text-sm text-slate-400">{description}</p>
      <p className="mt-4 inline-block rounded-md bg-slate-900 px-3 py-1.5 text-xs font-medium text-slate-400">
        Built in {builtInModule}
      </p>
    </div>
  );
}
