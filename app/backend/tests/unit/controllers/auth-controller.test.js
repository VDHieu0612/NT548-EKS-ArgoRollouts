import { hash } from 'bcryptjs';
import { signInWithEmail, signUpWithEmail } from '../../../controllers/auth-controller.js';
import User from '../../../models/user.js';
import { HTTP_STATUS, RESPONSE_MESSAGES } from '../../../utils/constants.js';

jest.mock('../../../models/user.js', () => ({
  __esModule: true,
  default: {
    findOne: jest.fn(),
    create: jest.fn(),
  },
}));

const createResponse = () => {
  const response = {
    status: jest.fn(),
    json: jest.fn(),
    cookie: jest.fn(),
  };
  response.status.mockReturnValue(response);
  response.json.mockReturnValue(response);
  response.cookie.mockReturnValue(response);
  return response;
};

describe('email and username authentication', () => {
  beforeEach(() => {
    jest.clearAllMocks();
  });

  it('preserves username and email casing when creating a user', async () => {
    const user = {
      _id: 'user-id',
      name: 'TravelWriter',
      username: 'TravelWriter',
      email: 'Writer@example.com',
    };
    User.findOne.mockResolvedValue(null);
    User.create.mockResolvedValue(user);
    const response = createResponse();

    await signUpWithEmail(
      {
        body: {
          username: ' TravelWriter ',
          email: ' Writer@EXAMPLE.COM ',
          password: 'password123',
        },
      },
      response
    );

    expect(User.create).toHaveBeenCalledWith(
      expect.objectContaining({
        name: 'TravelWriter',
        username: 'TravelWriter',
        email: 'Writer@example.com',
      })
    );
    expect(User.create.mock.calls[0][0].password).not.toBe('password123');
    expect(response.status).toHaveBeenCalledWith(HTTP_STATUS.OK);
    expect(response.json.mock.calls[0][0].user.username).toBe('TravelWriter');
  });

  it('rejects a username already owned by another user', async () => {
    User.findOne.mockImplementation(({ username }) =>
      Promise.resolve(username === 'TravelWriter' ? { _id: 'existing-user' } : null)
    );
    const response = createResponse();

    await signUpWithEmail(
      {
        body: {
          username: 'TravelWriter',
          email: 'different@example.com',
          password: 'password123',
        },
      },
      response
    );

    expect(response.status).toHaveBeenCalledWith(HTTP_STATUS.CONFLICT);
    expect(response.json).toHaveBeenCalledWith({
      success: false,
      message: RESPONSE_MESSAGES.USERS.USERNAME_ALREADY_IN_USE,
    });
    expect(User.create).not.toHaveBeenCalled();
  });

  it('authenticates using an exact-case username', async () => {
    const user = {
      _id: 'user-id',
      name: 'TravelWriter',
      username: 'TravelWriter',
      email: 'Writer@Example.com',
      password: await hash('password123', 10),
    };
    User.findOne.mockResolvedValue(user);
    const response = createResponse();

    await signInWithEmail(
      {
        body: {
          identifier: ' TravelWriter ',
          password: 'password123',
        },
      },
      response
    );

    expect(User.findOne).toHaveBeenCalledWith({
      $or: [{ email: 'TravelWriter' }, { username: 'TravelWriter' }],
    });
    expect(response.status).toHaveBeenCalledWith(HTTP_STATUS.OK);
    expect(response.json.mock.calls[0][0].user.email).toBe('Writer@Example.com');
  });

  it('matches email local-part exactly and normalizes only the domain', async () => {
    const user = {
      _id: 'user-id',
      name: 'TravelWriter',
      username: 'TravelWriter',
      email: 'Writer@example.com',
      password: await hash('password123', 10),
    };
    User.findOne.mockResolvedValue(user);
    const response = createResponse();

    await signInWithEmail(
      {
        body: {
          identifier: 'Writer@EXAMPLE.COM',
          password: 'password123',
        },
      },
      response
    );

    expect(User.findOne).toHaveBeenCalledWith({
      $or: [{ email: 'Writer@example.com' }, { username: 'Writer@EXAMPLE.COM' }],
    });
    expect(response.status).toHaveBeenCalledWith(HTTP_STATUS.OK);
  });

  it('does not match email local-parts with different casing', async () => {
    User.findOne.mockResolvedValue(null);
    const response = createResponse();

    await signInWithEmail(
      {
        body: {
          identifier: 'writer@EXAMPLE.COM',
          password: 'password123',
        },
      },
      response
    );

    expect(User.findOne).toHaveBeenCalledWith({
      $or: [{ email: 'writer@example.com' }, { username: 'writer@EXAMPLE.COM' }],
    });
    expect(response.status).toHaveBeenCalledWith(HTTP_STATUS.UNAUTHORIZED);
  });

  it('does not match a username with different casing', async () => {
    User.findOne.mockResolvedValue(null);
    const response = createResponse();

    await signInWithEmail(
      {
        body: {
          identifier: 'travelwriter',
          password: 'password123',
        },
      },
      response
    );

    expect(response.status).toHaveBeenCalledWith(HTTP_STATUS.UNAUTHORIZED);
  });
});
