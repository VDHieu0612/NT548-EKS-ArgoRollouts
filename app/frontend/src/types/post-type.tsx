type Post = {
  _id: string;
  authorId?: string;
  authorName: string;
  title: string;
  imageLink: string;
  timeOfPost: string;
  description: string;
  categories: string[];
};

export default Post;
