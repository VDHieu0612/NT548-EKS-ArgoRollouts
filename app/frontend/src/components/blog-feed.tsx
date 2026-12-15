import { api } from '@/lib/api';
import { useEffect, useState } from 'react';
import FeaturedPostCard from '@/components/featured-post-card';
import LatestPostCard from '@/components/latest-post-card';
import { FeaturedPostCardSkeleton } from '@/components/skeletons/featured-post-card-skeleton';
import { LatestPostCardSkeleton } from '@/components/skeletons/latest-post-card-skeleton';
import CategoryPill from '@/components/category-pill';
import { categories } from '@/utils/category-colors';
import type Post from '@/types/post-type';

export default function BlogFeed() {
  const [selectedCategory, setSelectedCategory] = useState('featured');
  const [posts, setPosts] = useState<Post[]>([]);
  const [latestPosts, setLatestPosts] = useState<Post[]>([]);
  const [loading, setLoading] = useState(true);
  const [searchInput, setSearchInput] = useState('');
  const [submittedQuery, setSubmittedQuery] = useState('');
  const [error, setError] = useState('');

  useEffect(() => {
    let active = true;
    setLoading(true);
    setError('');

    const request = submittedQuery
      ? api.get('/api/posts/search', {
          params: {
            q: submittedQuery,
            ...(selectedCategory !== 'featured' ? { category: selectedCategory } : {}),
          },
        })
      : api.get(
          selectedCategory === 'featured'
            ? '/api/posts/featured'
            : `/api/posts/categories/${selectedCategory}`
        );

    request
      .then((response) => {
        if (active) setPosts(response.data);
      })
      .catch(() => {
        if (active) {
          setPosts([]);
          setError('Unable to load posts. Please try again.');
        }
      })
      .finally(() => {
        if (active) setLoading(false);
      });

    return () => {
      active = false;
    };
  }, [selectedCategory, submittedQuery]);

  useEffect(() => {
    api
      .get('/api/posts/latest')
      .then((response) => {
        setLatestPosts(response.data);
      })
      .catch((error) => {
        console.error(error);
      });
  }, []);

  const handleSearch = (event: React.FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    const query = searchInput.trim();
    setSubmittedQuery(query);
    if (!query) setSearchInput('');
  };

  const heading = submittedQuery
    ? `Post related to "${submittedQuery}"${
        selectedCategory !== 'featured' ? ` and "${selectedCategory}"` : ''
      }`
    : selectedCategory === 'featured'
      ? 'Featured Posts'
      : `Posts related to "${selectedCategory}"`;

  return (
    <div className="mx-auto my-6">
      <div className="-mx-4 flex flex-wrap">
        <div className="w-full p-4 md:w-2/3">
          <form onSubmit={handleSearch} className="mb-6 flex gap-2">
            <label className="sr-only" htmlFor="post-search">
              Search posts
            </label>
            <input
              id="post-search"
              type="search"
              value={searchInput}
              onChange={(event) => setSearchInput(event.target.value)}
              placeholder="Search title, author, or content"
              className="min-w-0 flex-1 rounded-lg border border-slate-300 bg-white px-3 py-2 text-light-secondary dark:border-dark-secondary dark:bg-dark-card dark:text-dark-secondary"
            />
            <button
              type="submit"
              className="rounded-lg bg-light-primary px-4 py-2 font-medium text-white hover:bg-light-primary/80 dark:bg-dark-primary dark:text-dark-card"
            >
              Search
            </button>
          </form>
          <div className="-mb-1 cursor-text text-base tracking-wide text-slate-500 dark:text-dark-tertiary">
            What's hot?
          </div>
          <h1 className="mb-2 cursor-text text-xl font-semibold dark:text-dark-primary">
            {heading}
          </h1>
          <div className="flex flex-col gap-6">
            {loading
              ? Array(5)
                  .fill(0)
                  .map((_, index) => <FeaturedPostCardSkeleton key={index} />)
              : error
                ? <p role="alert">{error}</p>
                : posts.length === 0
                  ? <p>No posts found.</p>
                  : (submittedQuery ? posts : posts.slice(0, 5)).map((post, index) => (
                      <FeaturedPostCard key={post._id || index} post={post} />
                    ))}
          </div>
        </div>
        <div className="w-full p-4 md:w-1/3">
          <div className="mb-6">
            <div className="-mb-1 cursor-text text-base tracking-wide text-light-tertiary dark:text-dark-tertiary">
              Discover by topic
            </div>
            <h2 className="mb-2 cursor-text text-xl font-semibold dark:text-dark-primary">
              Categories
            </h2>
            <div className="flex flex-wrap gap-3 dark:rounded-lg dark:bg-dark-card dark:p-3">
              {categories.map((category) => (
                <button
                  key={category}
                  aria-label={category}
                  type="button"
                  onClick={() =>
                    setSelectedCategory(selectedCategory === category ? 'featured' : category)
                  }
                >
                  <CategoryPill category={category} selected={selectedCategory === category} />
                </button>
              ))}
            </div>
          </div>
          <div>
            <div className="-mb-1 cursor-text text-base tracking-wide text-slate-500 dark:text-dark-tertiary">
              What's new?
            </div>
            <h2 className="mb-2 cursor-text text-xl font-semibold dark:text-dark-primary">
              Latest Posts
            </h2>
            <div className="flex flex-col gap-4">
              {latestPosts.length === 0
                ? Array(5)
                    .fill(0)
                    .map((_, index) => <LatestPostCardSkeleton key={index} />)
                : latestPosts
                    .slice(0, 5)
                    .map((post, index) => <LatestPostCard key={index} post={post} />)}
            </div>
          </div>
        </div>
      </div>
    </div>
  );
}
