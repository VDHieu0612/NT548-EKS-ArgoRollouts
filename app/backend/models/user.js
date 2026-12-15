import { Schema, model } from 'mongoose';
import normalizeEmail from '../utils/normalize-email.js';

const userSchema = new Schema({
  name: {
    type: String,
    required: [true, 'User name is required.'],
  },
  username: {
    type: String,
    trim: true,
    unique: true,
    sparse: true,
  },
  email: {
    type: String,
    required: [true, 'Email is required.'],
    set: normalizeEmail,
    unique: true,
  },
  password: {
    type: String,
    required: false,
  },
  avatar: {
    type: String,
    required: false,
  },
  role: {
    type: String,
    default: 'user',
  },
  createdPosts: [{ type: Schema.Types.ObjectId, ref: 'Post' }],
});

export default model('User', userSchema);
