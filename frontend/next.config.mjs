let userConfig = undefined
try {
  userConfig = await import('./v0-user-next.config')
} catch (e) {
  // ignore error
}

/** @type {import('next').NextConfig} */
const nextConfig = {
  eslint: {
    ignoreDuringBuilds: true,
  },
  typescript: {
    ignoreBuildErrors: true,
  },
  images: {
    unoptimized: true,
  },
  // Avoid symlink issues on synced folders by disabling optimizePackageImports
  experimental: {
    webpackBuildWorker: true,
    parallelServerBuildTraces: true,
    parallelServerCompiles: true,
    optimizePackageImports: [],
  },
  // Use webpack instead of turbopack to avoid symlink issues
  webpack: (config) => {
    config.snapshot = {
      ...config.snapshot,
      managedPaths: [],
    }
    return config
  },
  async rewrites() {
    // Proxy backend APIs to FastAPI. Production must set one of these env vars.
    const apiTarget =
      process.env.API_PROXY_TARGET ||
      process.env.NEXT_PUBLIC_API_URL ||
      (process.env.NODE_ENV === 'development' ? 'http://127.0.0.1:8000' : '')

    if (!apiTarget) {
      throw new Error(
        'Set API_PROXY_TARGET or NEXT_PUBLIC_API_URL to the deployed backend URL.'
      )
    }

    const normalizedApiTarget = apiTarget.replace(/\/+$/, '')

    return [
      {
      },
      {
      },
      {
        source: '/api/simple-proposals/:path*',
        destination: `${normalizedApiTarget}/api/simple-proposals/:path*`,
      },
      // SOW endpoints are handled by Next.js API routes in app/api/sow/
      {
        source: '/api/ifa-sow/:path*',
        destination: `${normalizedApiTarget}/api/ifa-sow/:path*`,
      },
      {
        source: '/api/engagement-letter/:path*',
        destination: `${normalizedApiTarget}/api/engagement-letter/:path*`,
      },
      {
        source: '/api/health/:path*',
        destination: `${normalizedApiTarget}/api/health/:path*`,
      },
      {
        source: '/api/dashboard/:path*',
        destination: `${normalizedApiTarget}/api/dashboard/:path*`,
      },
    ]
  },
}

mergeConfig(nextConfig, userConfig)

function mergeConfig(nextConfig, userConfig) {
  if (!userConfig) {
    return
  }

  for (const key in userConfig) {
    if (
      typeof nextConfig[key] === 'object' &&
      !Array.isArray(nextConfig[key])
    ) {
      nextConfig[key] = {
        ...nextConfig[key],
        ...userConfig[key],
      }
    } else {
      nextConfig[key] = userConfig[key]
    }
  }
}

export default nextConfig
