import { render, screen } from '@testing-library/react'
import { describe, expect, it } from 'vitest'
import { BrandLogo } from './BrandLogo'

describe('BrandLogo 品牌 Logo', () => {
  it('默认渲染指向专属狐狸图的装饰性品牌标记', () => {
    const { container } = render(<BrandLogo />)
    const logo = container.querySelector('img')

    expect(logo).not.toBeNull()
    expect(logo).toHaveAttribute('src', '/my-agent-fox.png')
    expect(logo).toHaveAttribute('alt', '')
    expect(logo).toHaveAttribute('aria-hidden', 'true')
    expect(logo).toHaveClass('brand-logo', 'brand-logo--brand')
    expect(screen.queryByRole('img')).not.toBeInTheDocument()
  })

  it('hero 变体用于空会话问候区的大尺寸展示', () => {
    const { container } = render(<BrandLogo variant="hero" />)
    const logo = container.querySelector('img')

    expect(logo).toHaveClass('brand-logo', 'brand-logo--hero')
    expect(logo).toHaveAttribute('src', '/my-agent-fox.png')
  })
})
