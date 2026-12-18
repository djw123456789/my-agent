interface BrandLogoProps {
  variant?: 'brand' | 'hero'
}

export function BrandLogo({ variant = 'brand' }: BrandLogoProps) {
  return (
    <img
      className={`brand-logo brand-logo--${variant}`}
      src="/my-agent-fox.png"
      alt=""
      aria-hidden="true"
      draggable={false}
    />
  )
}
