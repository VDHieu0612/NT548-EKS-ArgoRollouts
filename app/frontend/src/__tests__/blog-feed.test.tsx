import { fireEvent, render, screen, waitFor } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { MemoryRouter } from 'react-router-dom';
import { api } from '@/lib/api';
import BlogFeed from '@/components/blog-feed';

jest.mock('@/lib/api', () => ({
  api: {
    get: jest.fn(),
  },
}));

const mockPosts = [
  {
    _id: 'post-1',
    authorId: 'user-1',
    authorName: 'Hiking Writer',
    title: 'A trip through the mountains',
    imageLink: 'https://example.com/mountains.jpg',
    timeOfPost: '2024-01-01T00:00:00.000Z',
    description: 'A story about a hiking trip.',
    categories: ['Nature'],
  },
];

const mockGet = jest.mocked(api.get);

function renderBlogFeed() {
  return render(
    <MemoryRouter>
      <BlogFeed />
    </MemoryRouter>
  );
}

describe('BlogFeed search', () => {
  beforeEach(() => {
    mockGet.mockReset();
    mockGet.mockImplementation(async (url, config) => {
      const query = config?.params?.q;
      const data = url.includes('/latest')
        ? []
        : url.includes('/search') && query === 'nothing'
          ? []
          : mockPosts;
      return { data } as Awaited<ReturnType<typeof api.get>>;
    });
  });

  it('only searches after submitting and replaces Featured Posts with all matching posts', async () => {
    const user = userEvent.setup();
    renderBlogFeed();

    await screen.findByText('Featured Posts');
    const searchInput = screen.getByRole('searchbox', { name: 'Search posts' });
    await user.type(searchInput, 'mountain');

    expect(mockGet).not.toHaveBeenCalledWith(
      '/api/posts/search',
      expect.anything()
    );

    await user.keyboard('{Enter}');

    expect(
      await screen.findByRole('heading', { name: 'Post related to "mountain"' })
    ).toBeInTheDocument();
    expect(await screen.findByText('A trip through the mountains')).toBeInTheDocument();
    expect(screen.queryByText('Featured Posts')).not.toBeInTheDocument();
    expect(mockGet).toHaveBeenCalledWith('/api/posts/search', {
      params: { q: 'mountain' },
    });
  });

  it('combines search results with the selected category', async () => {
    const user = userEvent.setup();
    renderBlogFeed();

    await screen.findByText('Featured Posts');
    await user.click(screen.getByRole('button', { name: 'Nature' }));
    await screen.findByText('Posts related to "Nature"');

    await user.type(screen.getByRole('searchbox', { name: 'Search posts' }), 'hiking');
    await user.click(screen.getByRole('button', { name: 'Search' }));

    expect(
      await screen.findByRole('heading', {
        name: 'Post related to "hiking" and "Nature"',
      })
    ).toBeInTheDocument();
    expect(mockGet).toHaveBeenCalledWith('/api/posts/search', {
      params: { q: 'hiking', category: 'Nature' },
    });
  });

  it('restores the selected category feed after submitting an empty query', async () => {
    const user = userEvent.setup();
    renderBlogFeed();

    await screen.findByText('Featured Posts');
    await user.click(screen.getByRole('button', { name: 'Nature' }));
    await screen.findByText('Posts related to "Nature"');
    const searchInput = screen.getByRole('searchbox', { name: 'Search posts' });
    await user.type(searchInput, 'hiking');
    await user.click(screen.getByRole('button', { name: 'Search' }));
    await screen.findByRole('heading', { name: 'Post related to "hiking" and "Nature"' });

    fireEvent.change(searchInput, { target: { value: '' } });
    await user.click(screen.getByRole('button', { name: 'Search' }));

    expect(await screen.findByText('Posts related to "Nature"')).toBeInTheDocument();
    await waitFor(() => {
      expect(mockGet).toHaveBeenLastCalledWith('/api/posts/categories/Nature');
    });
  });

  it('shows an empty-result message when no posts match', async () => {
    const user = userEvent.setup();
    renderBlogFeed();

    await screen.findByText('Featured Posts');
    await user.type(screen.getByRole('searchbox', { name: 'Search posts' }), 'nothing');
    await user.click(screen.getByRole('button', { name: 'Search' }));

    expect(await screen.findByText('No posts found.')).toBeInTheDocument();
  });
});
