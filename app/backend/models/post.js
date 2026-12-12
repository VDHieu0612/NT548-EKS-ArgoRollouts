import { Schema, model } from 'mongoose';

const postSchema = new Schema({
  authorName: String,
  authorId: { type: Schema.Types.ObjectId, ref: 'User', required: true },
  title: String,
  imageLink: String,
  categories: [String],
  description: String,
  isFeaturedPost: Boolean,
  timeOfPost: { type: Date, default: Date.now },
});

export default model('Post', postSchema);
