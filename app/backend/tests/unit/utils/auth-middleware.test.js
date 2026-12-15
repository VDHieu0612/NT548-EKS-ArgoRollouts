import jwt from 'jsonwebtoken';
import { authMiddleware } from '../../../utils/auth-middleware.js';
import { HTTP_STATUS, RESPONSE_MESSAGES } from '../../../utils/constants.js';

const { sign } = jwt;

const mockRes = () => {
  const res = {};
  res.status = jest.fn().mockReturnValue(res);
  res.json = jest.fn().mockReturnValue(res);
  return res;
};

describe('authMiddleware', () => {
  it('rejects missing token', () => {
    const req = { headers: {} };
    const res = mockRes();
    const next = jest.fn();

    authMiddleware(req, res, next);

    expect(res.status).toHaveBeenCalledWith(HTTP_STATUS.UNAUTHORIZED);
    expect(res.json).toHaveBeenCalledWith({ message: RESPONSE_MESSAGES.USERS.UNAUTHORIZED });
    expect(next).not.toHaveBeenCalled();
  });

  it('rejects invalid token', () => {
    const req = { headers: { authorization: 'Bearer not-a-token' } };
    const res = mockRes();
    const next = jest.fn();

    authMiddleware(req, res, next);

    expect(res.status).toHaveBeenCalledWith(HTTP_STATUS.UNAUTHORIZED);
    expect(res.json).toHaveBeenCalledWith({ message: RESPONSE_MESSAGES.USERS.INVALID_TOKEN });
    expect(next).not.toHaveBeenCalled();
  });

  it('attaches user and calls next for valid token', () => {
    const token = sign({ name: 'Ada', _id: 'user-1' }, process.env.JWT_SECRET, { expiresIn: '1h' });
    const req = { headers: { authorization: `Bearer ${token}` } };
    const res = mockRes();
    const next = jest.fn();

    authMiddleware(req, res, next);

    expect(req.user).toEqual({ name: 'Ada', _id: 'user-1' });
    expect(next).toHaveBeenCalledTimes(1);
  });
});
