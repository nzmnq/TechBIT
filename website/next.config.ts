import type { NextConfig } from 'next';

const nextConfig: NextConfig = {
  // Повна статична генерація під час збірки: працює на Cloudflare Pages і Vercel без серверних функцій.
  output: 'export',
  trailingSlash: true,
  images: {
    unoptimized: true,
  },
  poweredByHeader: false,
};

export default nextConfig;
